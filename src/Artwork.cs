using System;
using System.Drawing;
using System.Drawing.Drawing2D;

namespace StationeersSetup
{
    internal static class Artwork
    {
        // Orbital mark shared by the application icon and installer.
        public static void Mark(Graphics g, float left, float top, float size)
        {
            var saved = g.Save();
            g.TranslateTransform(left, top);
            g.ScaleTransform(size / 64f, size / 64f);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TranslateTransform(32, 32);
            g.RotateTransform(-32);
            using (var orbit = new Pen(Color.FromArgb(227, 249, 255), 3f))
            using (var surface = new LinearGradientBrush(new Rectangle(-22,-22,44,44), Color.FromArgb(124,238,223), Color.FromArgb(14,162,181), 115))
            using (var dot = new SolidBrush(Color.FromArgb(255,188,93)))
            using (var stripe = new Pen(Color.FromArgb(135,25,104,134),3.8f))
            {
                g.DrawArc(orbit, -31, -9, 62, 18, 180, 180);
                g.FillEllipse(surface, -20, -20, 40, 40);
                var mask = new GraphicsPath();
                mask.AddEllipse(-20,-20,40,40);
                var old = g.Save();
                g.SetClip(mask);
                g.DrawArc(stripe, -29, -21, 55, 18, 20, 140);
                g.DrawArc(stripe, -20, 4, 48, 11, 0, 180);
                g.Restore(old);
                mask.Dispose();
                g.DrawArc(orbit, -31, -9, 62, 18, 0, 180);
                g.FillEllipse(dot, 17,-23,8,8);
            }
            g.Restore(saved);
        }

        public static void Header(Graphics g, int width)
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (var field = new LinearGradientBrush(new Rectangle(0,0,width,100),Color.FromArgb(13,27,46),Color.FromArgb(21,51,74), 10f))
                g.FillRectangle(field, 0,0,width,99);
            var clip = g.Save();
            g.SetClip(new RectangleF(0,0,width,98));
            var stars = new Random(26);
            using (var star = new SolidBrush(Color.FromArgb(127,197,231,249)))
            using (var orbit = new Pen(Color.FromArgb(72,107,195,209),1f))
            using (var beacon = new SolidBrush(Color.FromArgb(255,188,93)))
            {
                for (int i = 0; i < 36; i++)
                {
                    float diameter = i % 6 == 0 ? 2.1f : 1.2f;
                    g.FillEllipse(star,stars.Next(width-205,width),stars.Next(5,95),diameter,diameter);
                }
                g.TranslateTransform(width-24,124);
                g.RotateTransform(-31);
                for (int i=0;i<4;i++) g.DrawEllipse(orbit,-158-i*32,-66-i*20,316+i*64,132+i*40);
                g.FillEllipse(beacon,-3,-89,6,6);
                g.FillEllipse(star,81,-59,5,5);
            }
            g.Restore(clip);
            Mark(g,24,18,62);
        }
    }
}
