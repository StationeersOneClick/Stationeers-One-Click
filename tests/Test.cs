// Offline Windows integration tests. Pass the directory with the two pinned release ZIPs.
// The installer sees only newly created fixture directories containing inert game files.
using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Threading;

namespace StationeersSetup
{
    static class Test
    {
        static string root, fixtures;
        static Package bep, pad;
        static int passed, count;
        const string plugin = @"BepInEx\plugins\StationeersLaunchPad\StationeersLaunchPad.dll";
        const string bootstrapper = "doorstop_config.ini";
        static readonly string[] folders = { @"BepInEx\plugins", @"BepInEx\config", @"BepInEx\patchers" };
        const string config = "[General]\r\nenabled = true\r\ntarget_assembly = BepInEx\\core\\BepInEx.Preloader.dll\r\nredirect_output_log=true\r\n";

        static void Check(bool ok, string name)
        {
            if (!ok) throw new Exception("FAIL " + name);
            Console.WriteLine("PASS " + name);
            passed++;
        }

        static void Expect<T>(Action call, string name) where T:Exception
        {
            try { call(); }
            catch (T e) { Check(true, name + " [" + e.GetType().Name + "]"); return; }
            throw new Exception("Unexpected success: " + name);
        }

        static string Hash(Stream data)
        {
            using (var s = SHA256.Create()) return BitConverter.ToString(s.ComputeHash(data)).Replace("-", "");
        }

        static string Hash(string path)
        {
            using (var data = File.OpenRead(path)) return Hash(data);
        }

        static string Snapshot(string folder)
        {
            return String.Join("\n", Directory.GetFileSystemEntries(folder,"*",SearchOption.AllDirectories)
                .OrderBy(f => f).Select(f => Directory.Exists(f) ? f + "\\" : f + " " + Hash(f)));
        }

        static Package Fixture(string filename, string version, string sha)
        {
            string from = Path.Combine(fixtures, filename);
            string copy = Path.Combine(root, filename);
            File.Copy(from, copy);
            Check(Hash(copy) == sha, "Fixture hash " + filename);
            return new Package { Path = copy, Version = version, SHA256 = sha };
        }

        static void Write(string file, string contents)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(file));
            File.WriteAllText(file, contents);
        }

        static string Game(string name)
        {
            string game = Path.Combine(root, name);
            Write(Path.Combine(game, "rocketstation.exe"), "mock");
            Write(Path.Combine(game, @"rocketstation_Data\Managed\Assembly-CSharp.dll"), "mock");
            return game;
        }

        static Installation Session(string game, Action<string> log = null, CancellationToken token = default(CancellationToken))
        {
            string run = Path.Combine(root, "run" + ++count);
            Directory.CreateDirectory(run);
            return new Installation(game, run, log ?? (s => {}), token);
        }

        static bool Matches(Package package, string folder)
        {
            using (var file = File.OpenRead(package.Path))
            using (var zip = new ZipArchive(file))
            {
                foreach (var entry in zip.Entries)
                {
                    using (var input = entry.Open())
                        if (Hash(input) != Hash(Path.Combine(folder, entry.FullName))) return false;
                }
                return true;
            }
        }

        static Package Modified(Package package, string append, string remove = null)
        {
            string copy = Path.Combine(root, "copy" + ++count + ".zip");
            File.Copy(package.Path, copy);
            using (var stream = File.Open(copy, FileMode.Open, FileAccess.ReadWrite))
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Update))
            {
                if (remove != null) zip.GetEntry(remove).Delete();
                if (append != null) using (var s = zip.CreateEntry(append).Open()) s.WriteByte(42);
            }
            return new Package { Path = copy, SHA256 = Hash(copy), Version = package.Version };
        }

        static void Fresh()
        {
            var game = Game("Clean client [x64]");
            var setup = Session(game);
            Check(!setup.Existing(), "New game");
            string previous = Snapshot(game);
            setup.Validate(new[] {bep,pad});
            Check(Snapshot(game) == previous && !Directory.Exists(Path.Combine(game, "BepInEx")),
                "Validation leaves the client untouched");
            Check(setup.Install(bep, false) == 22 && Matches(bep, game), "Fresh BepInEx, all 22 files byte-for-byte");
            Check(setup.Existing(), "Existing loader recognized");
            var folder = Path.Combine(game, @"BepInEx\plugins");
            Check(setup.Install(pad, true) == 4 && Matches(pad, folder), "LaunchPad 4 files and directory layout");
            Check(folders.All(f => Directory.Exists(Path.Combine(game, f))),
                "Setup created plugins, config and patchers without a first launch");
            Check(!File.Exists(Path.Combine(folder,"StationeersLaunchPad.dll")) &&
                File.Exists(Path.Combine(game,plugin)), "No misplaced LaunchPad DLL");
            Check(File.ReadAllText(Path.Combine(game,"rocketstation.exe")) == "mock" &&
                File.ReadAllText(Path.Combine(game,@"rocketstation_Data\Managed\Assembly-CSharp.dll")) == "mock" &&
                !File.Exists(Path.Combine(game,@"BepInEx\LogOutput.log")) &&
                !File.Exists(Path.Combine(game,@"BepInEx\config\BepInEx.cfg")),
                "Game files intact, no synthetic loader log or config");
            previous = Snapshot(game);
            setup = Session(game);
            setup.Validate(new[] {bep,pad});
            Check(setup.Install(bep,false) == 0 && setup.Install(pad,true) == 0 && previous == Snapshot(game),
                "Reinstall is a no-op");
            Check(!Directory.Exists(Path.Combine(setup.Run, "Backup")),
                "No backup needed when both packages already match");
        }

        static void Upgrade()
        {
            var game = Game("Upgrade");
            var setup = Session(game);
            var backup = Path.Combine(setup.Run,"Backup");
            var customFiles = new[]{bootstrapper, @"BepInEx\config\BepInEx.cfg", @"BepInEx\plugins\Other\Other.dll",
                @"BepInEx\plugins\StationeersLaunchPad\MySettings.ini", @"BepInEx\patchers\Extra.dll"};
            foreach(var f in customFiles) Write(Path.Combine(game,f),config);
            var oldFiles = new[]{ Installation.Core, "winhttp.dll", plugin };
            foreach (var f in oldFiles) Write(Path.Combine(game,f), "old " + f);
            setup.Validate(new[]{bep,pad});
            Check(setup.Install(bep,false) == 21 && setup.Install(pad,true) == 4, "Upgrade both packages");
            Check(customFiles.All(f => File.ReadAllText(Path.Combine(game,f)) == config),
                "Preserves custom Doorstop, BepInEx, mods, and unrelated files");
            Check(oldFiles.All(f => File.ReadAllText(Path.Combine(backup,f)) == "old " + f) &&
                Directory.GetFiles(backup,"*",SearchOption.AllDirectories).Length == 3, "Exact backups of all replaced files");

            setup = Session(game);
            Write(Path.Combine(game,bootstrapper), "enabled=false");
            Check(setup.Install(bep,false) == 1 && Matches(bep, game) &&
                File.ReadAllText(Path.Combine(setup.Run,"Backup",bootstrapper)) == "enabled=false",
                "Disabled Doorstop backed up and repaired");
        }

        static void Tampering()
        {
            var game = Game("Unsafe entries");
            var setup = Session(game);
            setup.Install(bep, false);
            string previous = Snapshot(game);
            var copy = Modified(pad,null);
            setup.Validate(new[]{bep, copy});
            File.AppendAllText(copy.Path, "changed");
            Expect<InvalidDataException>(() => setup.Install(copy,true), "Changed ZIP rejected after preflight");
            foreach (string bad in new[]{ "StationeersLaunchPad/../../../escape.txt", @"StationeersLaunchPad\..\evil.dll",
                "StationeersLaunchPad/CON.txt", "StationeersLaunchPad/evil./abc", "StationeersLaunchPad//x",
                "StationeersLaunchPad/f.dll:ADS", "StationeersLaunchPad/NUL", "StationeersLaunchPad/LAUNCHPADBOOSTER.dll",
                "StationeersLaunchPad/ABC~1.DLL", "wrong-folder/Other.dll", "/StationeersLaunchPad/x",
                "StationeersLaunchPad/CD. ", "StationeersLaunchPad/LPT1.log", "C:/StationeersLaunchPad/x" })
            {
                var badPackage = Modified(pad,bad);
                Expect<InvalidDataException>(() => setup.Validate(new[]{bep,badPackage}), "Reject " + bad);
            }
            Expect<InvalidDataException>(() => setup.Validate(new[]{Modified(bep,"rocketstation.exe"),pad}),
                "Disallow client file overwrite");
            Expect<InvalidDataException>(() => setup.Validate(new[]{Modified(bep,null,"winhttp.dll"),pad}),
                "Missing winhttp.dll");
            Expect<InvalidDataException>(() => setup.Validate(new[]{bep,Modified(pad,null,Installation.Client.Replace('\\','/'))}),
                "Missing client DLL");
            Check(previous == Snapshot(game), "Bad packages did not change game files");
        }

        static void Rollback()
        {
            var fresh = Game("Interrupted fresh installation");
            Session(fresh).Install(bep, false);
            string initial = Snapshot(fresh);
            var cancelFresh = new CancellationTokenSource();
            var first = Session(fresh, m => {
                if (m.StartsWith("Created " + plugin)) cancelFresh.Cancel();
            }, cancelFresh.Token);
            Expect<OperationCanceledException>(() => first.Install(pad,true), "Interrupt a fresh plugin install");
            Check(initial == Snapshot(fresh) && folders.All(f => !Directory.Exists(Path.Combine(fresh, f))),
                "Rollback removed all newly created plugin files and empty folders");

            var game = Game("Rollback");
            Write(Path.Combine(game,".doorstop_version"),"saved");
            Write(Path.Combine(game,Installation.Core),"old");
            Write(Path.Combine(game,plugin),"old");
            string previous = Snapshot(game);
            var cts = new CancellationTokenSource();
            var setup = Session(game, m => { if(m.StartsWith("Replaced "+Installation.Core)) cts.Cancel(); }, cts.Token);
            Expect<OperationCanceledException>(() => setup.Install(bep,false), "Cancel after changing several loader files");
            Check(previous == Snapshot(game), "Exact rollback on cancellation");
            using (var handle = File.Open(Path.Combine(game,Installation.Core),FileMode.Open,FileAccess.Read,FileShare.Read))
            {
                setup = Session(game);
                Expect<IOException>(() => setup.Install(bep,false), "Destination locked against replace");
                Check(previous == Snapshot(game), "Exact rollback with one locked file");
            }
            setup = Session(game);
            setup.Install(bep, false);
            previous = Snapshot(game);
            string name = Installation.Client.Replace('\\','/');
            var badAssembly = Modified(pad,name,name);
            Expect<BadImageFormatException>(() => setup.Install(badAssembly,true), "Invalid LaunchPad assembly rolls back");
            Check(previous == Snapshot(game), "Roll back LaunchPad without touching the verified loader");
            cts = new CancellationTokenSource();
            setup = Session(game, m => { if (m.StartsWith("Replaced " + plugin)) cts.Cancel(); }, cts.Token);
            Expect<OperationCanceledException>(() => setup.Install(pad,true), "Cancel while updating LaunchPad");
            Check(previous == Snapshot(game), "Exact rollback after cancelling LaunchPad");
        }

        static void LoaderChecks()
        {
            string game = Game("Loader integrity");
            Session(game).Install(bep, false);
            string preloader = Path.Combine(game, @"BepInEx\core\BepInEx.Preloader.dll");
            byte[] good = File.ReadAllBytes(preloader);
            File.WriteAllBytes(preloader, File.ReadAllBytes(Path.Combine(game, Installation.Core)));
            Expect<InvalidDataException>(() => Session(game).Install(pad, true), "Wrong assembly used as preloader");
            File.WriteAllBytes(preloader, good);
            Write(Path.Combine(game, bootstrapper), "enabled=false");
            Expect<InvalidDataException>(() => Session(game).Install(pad, true), "Disabled Doorstop");
            Write(Path.Combine(game, bootstrapper), config);
            Write(Path.Combine(game, "winhttp.dll"), "");
            Expect<IOException>(() => Session(game).Install(pad, true), "Empty loader DLL");
            Check(!Directory.Exists(Path.Combine(game, Installation.Plugins)),
                "Loader checks block plugin setup before writing");
        }

        static void Conflicts()
        {
            foreach(string conflict in new[]{@"BepInEx\core\BepInEx.Core.dll", @"BepInEx\plugins\StationeersMods.dll",
                @"BepInEx\plugins\StationeersMods\legacy.dll", @"BepInEx\plugins\StationeersLaunchPad.dll",
                @"BepInEx\plugins\extras\StationeersLaunchPad.dll", "winhttp.dll"}.Concat(folders))
            {
                var game = Game("Conflict"+ ++count);
                Write(Path.Combine(game,conflict),"old");
                var setup = Session(game);
                string original = Snapshot(game);
                Expect<IOException>(setup.CheckGame, "Block conflict " + conflict);
                Check(Snapshot(game) == original, "Leave conflicting files in place");
            }
            var invalid = Path.Combine(root, "Incomplete client");
            Write(Path.Combine(invalid, "rocketstation.exe"), "mock");
            Expect<IOException>(Session(invalid).CheckGame, "Missing game data");
            var empty = Game("No loader");
            Expect<IOException>(() => Session(empty).Install(pad, true), "Do not install LaunchPad without a loader");
            Check(!File.Exists(Path.Combine(empty,plugin)), "Missing loader leaves LaunchPad absent");
        }

        public static int Main(string[] args)
        {
            if (args.Length != 1 || !Directory.Exists(args[0]))
            {
                Console.Error.WriteLine("Usage: Test.exe <folder containing both official ZIPs>");
                return 2;
            }
            fixtures = Path.GetFullPath(args[0]);
            root = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, Guid.NewGuid().ToString("N").Substring(0,12));
            try
            {
                if (Directory.Exists(root)) throw new IOException("Fixture folder already exists.");
                Directory.CreateDirectory(root);
                Console.WriteLine("Test files: " + root);
                bep = Fixture("BepInEx_win_x64_5.4.23.6.zip", "5.4.23.6", "6C57A714A892EFB4E9E1FEF63D608A3391F30EC984031C465404E4EE381A0755");
                pad = Fixture("StationeersLaunchPad-client-v1.3.0.zip", "1.3.0", "2B198F40FB5A3B31E51C56C08ABC0167C9D1D05AD00098AB6F264D9623F9A61C");
                Fresh();
                Upgrade();
                Tampering();
                Rollback();
                LoaderChecks();
                Conflicts();
                Console.WriteLine(passed + " checks passed");
                return 0;
            }
            catch (Exception e) { Console.Error.WriteLine(e); return 1; }
        }
    }
}
