using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Threading;

namespace StationeersSetup
{
    internal sealed class Installation
    {
        internal const string Core = @"BepInEx\core\BepInEx.dll";
        const string Preloader = @"BepInEx\core\BepInEx.Preloader.dll";
        internal const string Plugins = @"BepInEx\plugins";
        internal const string Client = @"StationeersLaunchPad\StationeersLaunchPad.dll";
        internal readonly string Game, Run;
        readonly Action<string> log;
        readonly CancellationToken cancel;
        const long MaxBytes = 64 * 1024 * 1024;
        static readonly StringComparer IgnoreCase = StringComparer.OrdinalIgnoreCase;
        static readonly string[] LoaderFiles = {Core, Preloader, "winhttp.dll", "doorstop_config.ini"};
        static readonly string[] LoaderFolders = {Plugins, @"BepInEx\config", @"BepInEx\patchers"};
        static readonly string[] RootFiles = {"winhttp.dll", "doorstop_config.ini", "changelog.txt", ".doorstop_version"};
        static readonly Regex DeviceName = new Regex(@"^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])($|\.)",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

        public Installation(string game, string run, Action<string> logger, CancellationToken token)
        {
            Game = Path.GetFullPath(game).TrimEnd('\\');
            Run = Path.GetFullPath(run);
            log = logger;
            cancel = token;
        }

        // Reject links anywhere below the selected game folder, including broken links.
        internal static string Target(string root, string relative)
        {
            string path = root;
            foreach (string part in relative.Split('\\'))
            {
                if (part.Length == 0 || part.TrimEnd(' ', '.') != part || part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                    part.Contains("~") || DeviceName.IsMatch(part))
                    throw new InvalidDataException("Unsafe package path: " + relative);
                path = Path.Combine(path, part);
                try
                {
                    if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                        throw new IOException("Setup cannot write through a link. Check " + path);
                }
                catch (FileNotFoundException) { }
                catch (DirectoryNotFoundException) { }
            }
            return path;
        }

        internal static void RequireClosed()
        {
            Process[] found = Process.GetProcessesByName("rocketstation");
            try
            {
                if (found.Length != 0)
                    throw new IOException("Stationeers is open. Save your game and quit it, then retry setup.");
            }
            finally { foreach (Process process in found) process.Dispose(); }
        }

        public void CheckGame()
        {
            if (!Discovery.IsGame(Game))
                throw new IOException("Select the Stationeers client folder that contains rocketstation.exe and its game data.");
            RequireClosed();
            Target(Game, "rocketstation.exe");
            foreach (string folder in LoaderFolders)
                if (File.Exists(Target(Game, folder)))
                    throw new IOException("A file is blocking the required folder " + folder + ".");
            string plugins = Target(Game, Plugins);
            if (File.Exists(Target(Game, @"BepInEx\core\BepInEx.Core.dll")))
                throw new IOException("A different major version of BepInEx is installed here. Back it up and remove it before installing BepInEx 5.");
            if (Directory.Exists(Path.Combine(plugins, "StationeersMods")) || File.Exists(Path.Combine(plugins, "StationeersMods.dll")))
                throw new IOException(@"The legacy StationeersMods loader conflicts with LaunchPad. Move it out of BepInEx\plugins and retry.");
            if (Directory.Exists(plugins)) CheckDuplicates(plugins);
            if (File.Exists(Target(Game, "winhttp.dll")) && !File.Exists(Target(Game, Core)) &&
                !File.Exists(Target(Game, ".doorstop_version")))
                throw new IOException("An unrecognized winhttp.dll is already in this game folder. Check which loader uses it before retrying.");
        }

        void CheckDuplicates(string folder)
        {
            foreach (string file in Directory.EnumerateFiles(folder, "StationeersLaunchPad.dll"))
                if (!IgnoreCase.Equals(file, Path.Combine(Game, Plugins, Client)))
                    throw new IOException("Another copy of LaunchPad is in " + Path.GetDirectoryName(file) +
                        ". Move that copy outside the plugins folder before retrying.");
            foreach (string dir in Directory.EnumerateDirectories(folder))
                if ((File.GetAttributes(dir) & FileAttributes.ReparsePoint) == 0) CheckDuplicates(dir);
        }

        public bool Existing()
        {
            return LoaderFiles.Any(name => File.Exists(Target(Game, name))) ||
                File.Exists(Target(Game, Plugins + "\\" + Client));
        }

        static byte[] Hash(Stream s)
        {
            using (SHA256 hasher = SHA256.Create()) return hasher.ComputeHash(s);
        }

        static bool SameFile(string path, byte[] bytes)
        {
            if (!File.Exists(path)) return false;
            using (var f = File.OpenRead(path))
            using (var m = new MemoryStream(bytes, false))
                return f.Length == bytes.Length && Hash(f).SequenceEqual(Hash(m));
        }

        // Validate the archive before touching either installation. Bind each pass to
        // the hash obtained when downloading.
        Dictionary<string, byte[]> ReadPackage(Package package, bool plugin, bool extract)
        {
            var result = new Dictionary<string, byte[]>(IgnoreCase);
            using (var file = File.OpenRead(package.Path))
            {
                if (file.Length > MaxBytes || !IgnoreCase.Equals(BitConverter.ToString(Hash(file)).Replace("-", ""), package.SHA256))
                    throw new InvalidDataException("The downloaded ZIP changed. Restart setup to download a fresh copy.");
                file.Position = 0;
                using (var zip = new ZipArchive(file, ZipArchiveMode.Read))
                {
                    if (zip.Entries.Count > 512) throw new InvalidDataException("Unexpected number of files in the package.");
                    long total = 0;
                    foreach (ZipArchiveEntry entry in zip.Entries)
                    {
                        cancel.ThrowIfCancellationRequested();
                        string name = entry.FullName.Replace('/', '\\');
                        bool dir = name.EndsWith("\\");
                        if (dir) name = name.Substring(0, name.Length - 1);
                        string relative = plugin ? Plugins + "\\" + name : name;
                        Target(Game, relative);
                        if (dir && entry.Length == 0) continue;
                        // Keep the exact layout from the official Windows and client packages.
                        bool supported = plugin
                            ? name.StartsWith(@"StationeersLaunchPad\", StringComparison.OrdinalIgnoreCase)
                            : name.StartsWith(@"BepInEx\core\", StringComparison.OrdinalIgnoreCase) || RootFiles.Contains(name, IgnoreCase);
                        if (!supported || result.ContainsKey(relative) || entry.Length > MaxBytes - total || dir)
                            throw new InvalidDataException("Unexpected ZIP layout at " + name + ". Check the official release.");
                        total += entry.Length;
                        byte[] data = null;
                        if (extract)
                        {
                            data = new byte[(int)entry.Length];
                            using (var stream = entry.Open())
                            {
                                int n = 0;
                                while (n < data.Length)
                                {
                                    int count = stream.Read(data, n, data.Length - n);
                                    if (count == 0) throw new InvalidDataException("Incomplete file in the ZIP: " + name);
                                    n += count;
                                }
                                if (stream.ReadByte() != -1) throw new InvalidDataException("Invalid file length in the ZIP.");
                            }
                        }
                        result.Add(relative, data);
                    }
                }
            }
            foreach (string required in plugin ? new[] {Plugins + "\\" + Client} : LoaderFiles)
                if (!result.ContainsKey(required) || (extract && result[required].Length == 0))
                    throw new InvalidDataException("The release is missing " + required + ".");
            return result;
        }

        public void Validate(Package[] packages)
        {
            ReadPackage(packages[0], false, false);
            ReadPackage(packages[1], true, false);
        }

        // Existing enabled Doorstop files may contain custom startup settings.
        static bool KeepConfig(string file)
        {
            if (!File.Exists(file)) return false;
            string contents = File.ReadAllText(file);
            return Regex.IsMatch(contents, @"(?im)^\s*enabled\s*=\s*true\s*$") &&
                Regex.IsMatch(contents, @"(?im)^\s*target_assembly\s*=\s*BepInEx[\\/]core[\\/]BepInEx\.Preloader\.dll\s*$");
        }

        void RequireLoader()
        {
            foreach (string name in LoaderFiles)
            {
                var file = new FileInfo(Target(Game, name));
                if (!file.Exists || file.Length == 0)
                    throw new IOException("The BepInEx installation is missing " + name + ".");
            }
            var core = AssemblyName.GetAssemblyName(Target(Game, Core));
            var preloader = AssemblyName.GetAssemblyName(Target(Game, Preloader));
            if (core.Name != "BepInEx" || core.Version.Major != 5 ||
                preloader.Name != "BepInEx.Preloader" || preloader.Version.Major != 5)
                throw new InvalidDataException("Expected the BepInEx 5 loader and preloader.");
            if (!KeepConfig(Target(Game, "doorstop_config.ini")))
                throw new InvalidDataException("Doorstop is not configured to load BepInEx.");
        }

        // Create only missing directories, keeping their order for non-recursive rollback.
        void EnsureDirectory(string relative, Stack<string> created)
        {
            if (String.IsNullOrEmpty(relative) || Directory.Exists(Target(Game, relative))) return;
            EnsureDirectory(Path.GetDirectoryName(relative), created);
            cancel.ThrowIfCancellationRequested();
            RequireClosed();
            Directory.CreateDirectory(Target(Game, relative));
            created.Push(relative);
            log("Created folder " + relative);
        }

        sealed class Change
        {
            public string Destination, Backup, Relative;
            public byte[] Contents;
        }

        static void WriteAtomic(string path, byte[] bytes, bool replace)
        {
            string directory = Path.GetDirectoryName(path);
            string pending = Path.Combine(directory, ".setup-" + Guid.NewGuid().ToString("N") + ".tmp");
            try
            {
                using (FileStream stream = new FileStream(pending, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    stream.Write(bytes, 0, bytes.Length);
                    stream.Flush(true);
                }
                if (replace) File.Replace(pending, path, null);
                else File.Move(pending, path);
            }
            finally { if (File.Exists(pending)) File.Delete(pending); }
        }

        public int Install(Package package, bool plugin)
        {
            CheckGame();
            if (plugin) RequireLoader();
            var files = ReadPackage(package, plugin, true);
            var pending = new List<Change>();
            foreach (var item in files)
            {
                cancel.ThrowIfCancellationRequested();
                string path = Target(Game, item.Key);
                if (Directory.Exists(path)) throw new IOException("A folder is blocking the file " + path);
                if (SameFile(path, item.Value)) continue;
                if (IgnoreCase.Equals(item.Key, "doorstop_config.ini") && KeepConfig(path))
                {
                    log("Kept existing Doorstop configuration.");
                    continue;
                }
                var change = new Change { Destination = path, Relative = item.Key, Contents = item.Value };
                if (File.Exists(path))
                {
                    change.Backup = Target(Run, @"Backup\" + item.Key);
                    Directory.CreateDirectory(Path.GetDirectoryName(change.Backup));
                    File.Copy(path, change.Backup, false);
                    log("Backed up " + item.Key);
                }
                pending.Add(change);
            }
            var applied = new Stack<Change>();
            var created = new Stack<string>();
            try
            {
                // BepInEx generates its configuration files on first use. Only prepare the folders.
                if (plugin)
                    foreach (string folder in LoaderFolders) EnsureDirectory(folder, created);
                foreach (var change in pending)
                {
                    cancel.ThrowIfCancellationRequested();
                    EnsureDirectory(Path.GetDirectoryName(change.Relative), created);
                    cancel.ThrowIfCancellationRequested();
                    RequireClosed();
                    Target(Game, change.Relative);
                    WriteAtomic(change.Destination, change.Contents, change.Backup != null);
                    applied.Push(change);
                    log((change.Backup == null ? "Created " : "Replaced ") + change.Relative);
                    if (!SameFile(change.Destination, change.Contents))
                        throw new IOException("Could not verify " + change.Relative);
                }
                cancel.ThrowIfCancellationRequested();
                if (!plugin) RequireLoader();
                else if (AssemblyName.GetAssemblyName(Target(Game, Plugins + "\\" + Client)).Name != "StationeersLaunchPad")
                    throw new InvalidDataException("Unexpected LaunchPad client assembly.");
                log("Verified " + (plugin ? "LaunchPad " : "BepInEx ") + package.Version + " (" + pending.Count + " files changed).");
                return pending.Count;
            }
            catch (Exception failure)
            {
                var errors = new List<string>();
                foreach (var change in applied)
                {
                    try
                    {
                        Target(Game, change.Relative);
                        if (!SameFile(change.Destination, change.Contents))
                            throw new IOException("Changed by another program: " + change.Relative);
                        if (change.Backup == null) File.Delete(change.Destination);
                        else WriteAtomic(change.Destination, File.ReadAllBytes(change.Backup), true);
                    }
                    catch (Exception e) { errors.Add(e.Message); }
                }
                foreach (string relative in created)
                {
                    try
                    {
                        string path = Target(Game, relative);
                        if (Directory.Exists(path) && !Directory.EnumerateFileSystemEntries(path).Any())
                            Directory.Delete(path, false);
                    }
                    catch (Exception e) { errors.Add(e.Message); }
                }
                if (errors.Count > 0)
                    throw new IOException("Could not fully undo this step. Close Stationeers and check the Backup folder in setup files. " +
                        String.Join(" ", errors), failure);
                log("Undid changes from the interrupted package.");
                throw;
            }
        }
    }
}
