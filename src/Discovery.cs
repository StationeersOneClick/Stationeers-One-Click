using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace StationeersSetup
{
    internal static class Discovery
    {
        private const string SteamKey = @"SOFTWARE\Valve\Steam";
        private const string UninstallKey = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 544550";

        // Never accept a partial path, URL, UNC share or device path from a registry or VDF entry.
        private static string LocalPath(string value)
        {
            if (String.IsNullOrWhiteSpace(value)) return null;
            value = value.Trim().Trim('"').Replace('/', '\\');
            if (value.Length < 3 || !Char.IsLetter(value[0]) || value[1] != ':' || value[2] != '\\' ||
                value.IndexOf(':', 2) != -1) return null;
            try
            {
                string full = Path.GetFullPath(value);
                return full.Length > 3 ? full.TrimEnd('\\') : full;
            }
            catch (ArgumentException) { }
            catch (NotSupportedException) { }
            catch (IOException) { }
            catch (SecurityException) { }
            return null;
        }

        private static void AddFolder(List<string> list, string path)
        {
            string folder = LocalPath(path);
            if (folder != null && !list.Contains(folder, StringComparer.OrdinalIgnoreCase) && Directory.Exists(folder))
                list.Add(folder);
        }

        private static string ReadRegistry(RegistryHive hive, RegistryView view, string key, string name)
        {
            try
            {
                using (var root = RegistryKey.OpenBaseKey(hive, view))
                using (var entry = root.OpenSubKey(key))
                    return entry == null ? null : LocalPath(entry.GetValue(name) as string);
            }
            catch (IOException) { }
            catch (SecurityException) { }
            catch (UnauthorizedAccessException) { }
            return null;
        }

        private static List<string> SteamRoots()
        {
            var roots = new List<string>();
            AddFolder(roots, ReadRegistry(RegistryHive.CurrentUser, RegistryView.Default, SteamKey, "SteamPath"));
            string exe = ReadRegistry(RegistryHive.CurrentUser, RegistryView.Default, SteamKey, "SteamExe");
            if (exe != null && File.Exists(exe)) AddFolder(roots, Path.GetDirectoryName(exe));
            foreach (var view in new[] { RegistryView.Registry32, RegistryView.Registry64 })
                AddFolder(roots, ReadRegistry(RegistryHive.LocalMachine, view, SteamKey, "InstallPath"));
            AddFolder(roots, Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Steam"));
            AddFolder(roots, Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Steam"));
            return roots;
        }

        public static bool IsGame(string folder)
        {
            folder = LocalPath(folder);
            return folder != null && File.Exists(Path.Combine(folder, "rocketstation.exe")) &&
                File.Exists(Path.Combine(folder, "rocketstation_Data", "Managed", "Assembly-CSharp.dll"));
        }

        // Both Valve formats use quoted key/value pairs. Ignore comments and container keys.
        private static readonly Regex Pair = new Regex(
            @"//[^\r\n]*|""(?<key>\w+)""\s*""(?<value>(?:\\.|[^""\\\r\n])*)""");

        private static IEnumerable<KeyValuePair<string, string>> ReadPairs(string file)
        {
            if (!File.Exists(file)) yield break;
            string content;
            try
            {
                using (var stream = File.Open(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (var reader = new StreamReader(stream))
                {
                    if (stream.Length > 16 * 1024 * 1024) yield break;
                    content = reader.ReadToEnd();
                }
            }
            catch (IOException) { yield break; }
            catch (SecurityException) { yield break; }
            catch (UnauthorizedAccessException) { yield break; }
            foreach (Match match in Pair.Matches(content))
                if (match.Groups["key"].Success)
                    yield return new KeyValuePair<string, string>(match.Groups["key"].Value,
                        match.Groups["value"].Value.Replace(@"\\", @"\"));
        }

        private static void ReadLibrary(List<string> games, string library)
        {
            string apps = Path.Combine(library, "steamapps");
            string common = Path.Combine(apps, "common");
            foreach (var item in ReadPairs(Path.Combine(apps, "appmanifest_544550.acf")))
            {
                if (!item.Key.Equals("installdir", StringComparison.OrdinalIgnoreCase)) continue;
                string name = item.Value;
                if (String.IsNullOrWhiteSpace(name) || name.EndsWith(".", StringComparison.Ordinal) || name.EndsWith(" ", StringComparison.Ordinal) ||
                    name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0) continue;
                string game = Path.Combine(common, name);
                if (IsGame(game)) { AddFolder(games, game); return; }
            }
            string fallback = Path.Combine(common, "Stationeers");
            if (IsGame(fallback)) AddFolder(games, fallback);
        }

        internal static List<string> SearchLibraries(List<string> roots)
        {
            var libraries = new List<string>(roots);
            foreach (string root in roots)
            {
                foreach (string subfolder in new[] { "steamapps", "config" })
                {
                    foreach (var pair in ReadPairs(Path.Combine(root, subfolder, "libraryfolders.vdf")))
                    {
                        // Modern VDF stores "path" in each numbered block. Older VDF uses the number as the key.
                        uint index;
                        if (pair.Key.Equals("path", StringComparison.OrdinalIgnoreCase) || UInt32.TryParse(pair.Key, out index))
                            AddFolder(libraries, pair.Value);
                    }
                }
            }
            var games = new List<string>();
            foreach (string library in libraries) ReadLibrary(games, library);
            return games;
        }

        public static List<string> FindGames()
        {
            // Check common Steam libraries even if an older Steam installation left no registry entry.
            var roots = SteamRoots();
            foreach (DriveInfo drive in DriveInfo.GetDrives())
            {
                if (drive.DriveType != DriveType.Fixed) continue;
                AddFolder(roots, Path.Combine(drive.Name, "Steam"));
                AddFolder(roots, Path.Combine(drive.Name, "Games", "Steam"));
                AddFolder(roots, Path.Combine(drive.Name, "SteamLibrary"));
            }
            var games = SearchLibraries(roots);
            foreach (var view in new[] { RegistryView.Registry32, RegistryView.Registry64 })
            {
                string folder = ReadRegistry(RegistryHive.LocalMachine, view, UninstallKey, "InstallLocation");
                if (IsGame(folder)) AddFolder(games, folder);
            }
            return games;
        }
    }
}
