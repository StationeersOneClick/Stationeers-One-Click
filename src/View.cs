using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace StationeersSetup
{
    internal sealed partial class Wizard
    {
        const int W = 610, H = 538;
        static Color Ink = Color.FromArgb(21,39,59), Muted = Color.FromArgb(78,98,117),
            Accent = Color.FromArgb(0,110,112), Paper = Color.FromArgb(242,247,250),
            Warn = Color.FromArgb(166,57,32);
        float scale;
        Button main, back, browse;
        LinkLabel files;
        ComboBox choices;
        Label heading, body;
        readonly Label[] names = new Label[4], notes = new Label[4];
        readonly ToolTip tips = new ToolTip { AutoPopDelay = 30000 };
        int D(int px) { return (int)Math.Round(px * scale); }
        Font Type(int pixels, bool bold)
        {
            return new Font(bold ? "Segoe UI Semibold" : "Segoe UI", pixels * scale, FontStyle.Regular, GraphicsUnit.Pixel);
        }
        Label AddLabel(int x, int y, int w, int h, int fontSize, bool bold, Color color)
        {
            var label = new Label { Font = Type(fontSize,bold), ForeColor = color, BackColor = Color.Transparent,
                UseMnemonic = false, AutoEllipsis = true, TextAlign = ContentAlignment.MiddleLeft };
            label.SetBounds(D(x),D(y),D(w),D(h));
            Controls.Add(label);
            return label;
        }
        Button AddButton(string text, int x, int y, int w, int h, bool primary)
        {
            var b = new Button { FlatStyle = FlatStyle.Flat, BackColor = primary ? Accent : Color.White,
                ForeColor = primary ? Color.White : Ink, Text = text, Font = Type(14,true), Cursor = Cursors.Hand, UseMnemonic = false };
            b.SetBounds(D(x),D(y),D(w),D(h));
            b.FlatAppearance.BorderSize = primary ? 0 : 1;
            b.FlatAppearance.BorderColor = Color.FromArgb(190,205,215);
            b.FlatAppearance.MouseOverBackColor = primary ? Color.FromArgb(4,88,95) : Color.FromArgb(226,239,245);
            b.FlatAppearance.MouseDownBackColor = primary ? Color.FromArgb(3,75,79) : Color.FromArgb(213,230,239);
            Controls.Add(b);
            return b;
        }

        void BuildView()
        {
            Text = "Stationeers Mod Setup";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            BackColor = Color.White;
            StartPosition = FormStartPosition.CenterScreen;
            DoubleBuffered = true;
            using (Graphics g = CreateGraphics())
                scale = Math.Min(g.DpiX / 96f, Math.Min((Screen.FromControl(this).WorkingArea.Height-65f)/H,
                    (Screen.FromControl(this).WorkingArea.Width-20f)/W));
            ClientSize = new Size(D(W),D(H));
            AddLabel(98,18,380,24,13,true,Color.FromArgb(143,225,218)).Text = "STATIONEERS     /     MOD SETUP";
            AddLabel(96,39,395,42,28,true,Color.White).Text = "BepInEx + LaunchPad";
            for (int i=0; i<4; i++)
            {
                int y=114+i*62;
                names[i] = AddLabel(73,y,498,23,16,true,Ink);
                notes[i] = AddLabel(73,y+23,508,23,14,false,Muted);
            }
            choices = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Font = Type(13,false), Visible = false };
            choices.SetBounds(D(75),D(137),D(408),D(24));
            choices.DropDownWidth = D(500);
            Controls.Add(choices);
            browse = AddButton("Browse...",495,128,88,30,false);
            heading = AddLabel(26,373,560,30,19,true,Ink);
            body = AddLabel(26,409,560,56,15,false,Muted);
            body.TextAlign = ContentAlignment.TopLeft;
            files = new LinkLabel { Text = "Setup files", LinkBehavior = LinkBehavior.HoverUnderline, LinkColor = Accent,
                ActiveLinkColor = Ink, VisitedLinkColor = Accent, Font = Type(14,true), TextAlign = ContentAlignment.MiddleLeft };
            files.SetBounds(D(27),D(476),D(176),D(40));
            Controls.Add(files);
            back = AddButton("Cancel",290,476,100,40,false);
            main = AddButton("Continue",400,476,183,40,true);
            CancelButton = back;
            FormClosed += delegate { tips.Dispose(); cancel.Dispose(); };
        }

        string VersionLabel(int index)
        {
            return packages == null ? "" : "  " + packages[index].Version;
        }

        internal void ShowPage(Page view, int position, string title, string detail)
        {
            SuspendLayout();
            page = view;
            step = position;
            bool choose = page == Page.Choose;
            bool done = page == Page.Done;
            bool failed = page == Page.Failed;
            bool pick = choose && found.Count > 0;
            heading.Text = title;
            heading.ForeColor = failed ? Warn : done ? Accent : Ink;
            body.Text = detail;
            tips.SetToolTip(body, detail);
            choices.Visible = pick;
            browse.Visible = pick || page == Page.Update;
            names[0].Text = "Stationeers folder";
            names[1].Text = "Official downloads";
            names[2].Text = "BepInEx" + VersionLabel(0);
            names[3].Text = "LaunchPad" + VersionLabel(1);
            notes[0].Visible = !pick;
            notes[0].Width = D(browse.Visible ? 410 : 508);
            notes[0].Text = game ?? (choose ? "Select the game executable to continue." : "Searching Steam libraries...");
            tips.SetToolTip(notes[0],game ?? "");
            notes[1].Text = packages != null ? "Both release archives checked." :
                "Get the latest stable BepInEx 5 and LaunchPad client from GitHub.";
            notes[2].Text = loaderReady ? "Installed and verified beside rocketstation.exe." :
                "Install the Windows x64 loader in the game folder.";
            notes[3].Text = done || page == Page.Extract ? @"BepInEx\plugins\StationeersLaunchPad" :
                "Create the plugin folder and install LaunchPad with the game closed.";
            main.Visible = choose || page == Page.Update || failed || done;
            back.Enabled = page != Page.Stopping;
            back.Visible = !done;
            main.Text = choose ? (pick ? "Use this folder" : "Browse...") : page == Page.Update ? "Check and install" :
                failed ? "Retry" : "Finish";
            back.Text = failed ? "Close" : "Cancel";
            files.Visible = run != null && System.IO.Directory.Exists(run);
            files.Text = done ? "Open plugin folder" : "Open setup files";
            files.BackColor = body.BackColor = heading.BackColor = Paper;
            tips.SetToolTip(files, done ? @"BepInEx\plugins\StationeersLaunchPad" : run ?? "");
            if (main.Visible) main.Select();
            ResumeLayout();
            Invalidate(true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (scale <= 0) return;
            var g = e.Graphics;
            g.ScaleTransform(scale,scale);
            Artwork.Header(g,W);
            using (var footer = new SolidBrush(Paper)) g.FillRectangle(footer,0,360,W+1,H-359);
            using (var rule = new Pen(Color.FromArgb(213,225,232),1)) g.DrawLine(rule,0,360,W,360);
            using (var line = new Pen(Color.FromArgb(204,219,226),1.6f)) g.DrawLine(line,43,146,43,310);
            using (var numerals = new Font("Segoe UI Semibold",14,FontStyle.Regular,GraphicsUnit.Pixel))
            using (var center = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
            {
                for (int i=0;i<4;i++)
                {
                    bool active = i==step, complete = i<step, error = active && page == Page.Failed;
                    int y = 135+i*62;
                    Color bg = error ? Warn : active ? Accent : complete ? Color.FromArgb(218,244,238) : Color.FromArgb(234,240,244);
                    using (var circle = new SolidBrush(bg)) g.FillEllipse(circle,28,y-15,30,30);
                    if (complete)
                    {
                        using (var tick = new Pen(Accent,2.4f) {StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round})
                            g.DrawLines(tick, new[] {new Point(37,y),new Point(41,y+4),new Point(49,y-4)});
                    }
                    else
                        using (var number = new SolidBrush(active ? Color.White : Muted))
                            g.DrawString(error ? "!" : (i+1).ToString(), numerals, number, new RectangleF(28,y-16,30,31),center);
                }
            }
        }
    }
}
