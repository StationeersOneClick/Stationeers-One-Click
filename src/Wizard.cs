using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("Stationeers Mod Setup")]
[assembly: AssemblyDescription("Install BepInEx 5 and the Stationeers LaunchPad client")]
[assembly: AssemblyProduct("Stationeers Mod Setup")]
[assembly: AssemblyVersion("1.1.0.0")]
[assembly: AssemblyFileVersion("1.1.0.0")]

namespace StationeersSetup
{
    internal static class Program
    {
        [STAThread]
        static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            bool first;
            using (var mutex = new Mutex(true, @"Local\StationeersModSetup_0B488DB3", out first))
            {
                if (!first)
                {
                    MessageBox.Show("Setup is already open. Switch back to the existing setup window.", "Stationeers Mod Setup");
                    return;
                }
                using (var form = new Wizard()) Application.Run(form);
            }
        }
    }

    internal sealed partial class Wizard : Form
    {
        internal enum Page { Finding, Choose, Update, Download, Loader, Extract, Done, Failed, Stopping }
        Page page;
        int step;
        string game, run;
        List<string> found = new List<string>();
        Package[] packages;
        Installation setup;
        bool busy, loaderReady;
        readonly CancellationTokenSource cancel = new CancellationTokenSource();
        readonly object logLock = new object();

        internal Wizard()
        {
            BuildView();
            Shown += async delegate { await Execute(Locate); };
            main.Click += async delegate
            {
                switch (page)
                {
                    case Page.Choose:
                        if (choices.Visible && choices.SelectedIndex >= 0)
                        {
                            game = (string)choices.SelectedItem;
                            await Execute(Prepare);
                        }
                        else await Browse();
                        break;
                    case Page.Update: await Execute(InstallPackages); break;
                    case Page.Failed: await Execute(Locate); break;
                    case Page.Done: Close(); break;
                }
            };
            browse.Click += async delegate { await Browse(); };
            back.Click += delegate { Close(); };
            files.LinkClicked += delegate
            {
                try
                {
                    string folder = page == Page.Done ? Path.Combine(game,Installation.Plugins,"StationeersLaunchPad") : run;
                    if (folder != null && Directory.Exists(folder))
                        Process.Start(new ProcessStartInfo(folder) { UseShellExecute = true });
                }
                catch (Exception e) { MessageBox.Show(this, e.Message, "Open folder"); }
            };
            FormClosing += delegate(object sender, FormClosingEventArgs e)
            {
                if (!busy) return;
                e.Cancel = true;
                if (cancel.IsCancellationRequested) return;
                cancel.Cancel();
                ShowPage(Page.Stopping, step, "Stopping setup", "Finishing the current file operation.");
            };
        }

        void Log(string line)
        {
            if (run == null) return;
            lock (logLock)
            {
                try { File.AppendAllText(Path.Combine(run,"Setup.log"), DateTime.Now.ToString("HH:mm:ss") + "  " + line + Environment.NewLine); }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
        }

        async Task Execute(Func<Task> action)
        {
            if (busy) return;
            busy = true;
            try { await action(); }
            catch (OperationCanceledException) { Log("Setup stopped by user."); }
            catch (Exception error)
            {
                Log(error.ToString());
                string title = loaderReady ? "BepInEx is installed. LaunchPad is pending." : "Setup could not continue";
                string message = error is UnauthorizedAccessException ?
                    "Windows denied access. Check that your account can write to the Steam library and that no files are locked." : error.Message;
                ShowPage(Page.Failed, step, title, message);
            }
            finally
            {
                busy = false;
                if (cancel.IsCancellationRequested) Close();
            }
        }

        async Task Locate()
        {
            game = run = null;
            setup = null;
            loaderReady = false;
            packages = null;
            ShowPage(Page.Finding, 0, "Looking for Stationeers", "Checking Steam libraries and the game's installation record.");
            string baseDir = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            run = Path.Combine(baseDir, "StationeersSetup", DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N").Substring(0,6));
            Directory.CreateDirectory(run);
            Log("Stationeers Mod Setup 1.1.0");
            found = await Task.Run(() => Discovery.FindGames());
            cancel.Token.ThrowIfCancellationRequested();
            if (found.Count != 1)
            {
                choices.Items.Clear();
                choices.Items.AddRange(found.ToArray());
                choices.SelectedIndex = found.Count == 0 ? -1 : 0;
                ShowPage(Page.Choose, 0, found.Count == 0 ? "Where is Stationeers installed?" : "Choose the Steam installation",
                    found.Count == 0 ? "Browse to rocketstation.exe. In Steam, right-click Stationeers and choose Manage > Browse local files." :
                    "More than one copy was found. Select the one you use in Steam or browse to rocketstation.exe.");
                return;
            }
            game = found[0];
            await Prepare();
        }

        async Task Browse()
        {
            using (var dialog = new OpenFileDialog())
            {
                dialog.Title = "Select rocketstation.exe in your Stationeers game folder";
                dialog.Filter = "Stationeers client (rocketstation.exe)|rocketstation.exe";
                dialog.RestoreDirectory = true;
                dialog.CheckFileExists = true;
                if (game != null) dialog.InitialDirectory = game;
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                string folder = Path.GetDirectoryName(dialog.FileName);
                if (!Path.GetFileName(dialog.FileName).Equals("rocketstation.exe", StringComparison.OrdinalIgnoreCase) ||
                    !Discovery.IsGame(folder))
                {
                    MessageBox.Show(this, "Select the client copy of rocketstation.exe with rocketstation_Data beside it.",
                        "Stationeers not found", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                game = folder;
            }
            await Execute(Prepare);
        }

        async Task Prepare()
        {
            ShowPage(Page.Finding, 0, "Checking the game folder", "Looking for an existing installation and checking for conflicts.");
            Log("Selected " + game);
            setup = new Installation(game, run, Log, cancel.Token);
            bool existing = await Task.Run(() =>
            {
                setup.CheckGame();
                return setup.Existing();
            });
            cancel.Token.ThrowIfCancellationRequested();
            if (existing)
            {
                ShowPage(Page.Update, 1, "An existing installation was found",
                    "Setup will check the latest releases and back up any files it replaces. Other plugins and BepInEx settings stay in place.");
                return;
            }
            await InstallPackages();
        }

        void Status(string line)
        {
            Log(line);
            if (cancel.IsCancellationRequested) return;
            BeginInvoke((Action)delegate
            {
                if (page == Page.Download && !cancel.IsCancellationRequested)
                    body.Text = line;
            });
        }

        async Task InstallPackages()
        {
            ShowPage(Page.Download, 1, "Getting the latest releases", "Checking GitHub for stable Windows packages...");
            var token = cancel.Token;
            packages = await Task.Run(() =>
            {
                setup.CheckGame();
                var pair = Downloads.Fetch(run, Status, token);
                using (var output = File.Create(Path.Combine(run,"download-manifest.json")))
                    new DataContractJsonSerializer(typeof(Package[])).WriteObject(output, pair);
                File.WriteAllLines(Path.Combine(run,"SHA256SUMS.txt"),
                    pair.Select(p => p.SHA256 + "  " + Path.GetFileName(p.Path)), Encoding.ASCII);
                setup.Validate(pair);
                return pair;
            });
            token.ThrowIfCancellationRequested();
            ShowPage(Page.Loader, 2, "Installing BepInEx", "Installing and verifying the loader beside rocketstation.exe...");
            await Task.Run(() => setup.Install(packages[0], false));
            loaderReady = true;
            token.ThrowIfCancellationRequested();
            ShowPage(Page.Extract, 3, "Installing LaunchPad", @"Creating the BepInEx folders and verifying the client files in BepInEx\plugins...");
            int changed = await Task.Run(() => setup.Install(packages[1], true));
            Log("Setup complete.");
            ShowPage(Page.Done, 4, "Ready to play", (changed == 0 ? "LaunchPad is already up to date. " : "LaunchPad is installed. ") +
                "Next time you play, look for LaunchPad at the bottom of the loading screen.");
        }
    }
}
