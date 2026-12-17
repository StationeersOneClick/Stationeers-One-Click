using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using StationeersSetup;

class IconBuilder
{
    static void Main()
    {
        int[] sizes = {16,24,32,48,64,128,256};
        using (var output = new BinaryWriter(File.Create("StationeersSetup.ico")))
        using (var frames = new MemoryStream())
        {
            output.Write((short)0);
            output.Write((short)1);
            output.Write((short)sizes.Length);
            foreach (int n in sizes)
            {
                var offset = (int)frames.Length;
                using (var icon = new Bitmap(n,n,PixelFormat.Format32bppArgb))
                {
                    using (Graphics g = Graphics.FromImage(icon))
                    {
                        g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                        using (var bg = new SolidBrush(Color.FromArgb(13,30,51))) g.FillEllipse(bg,0,0,n,n);
                        Artwork.Mark(g, 0, 0, n);
                    }
                    icon.Save(frames,ImageFormat.Png);
                }
                output.Write((byte)n);
                output.Write((byte)n);
                output.Write((short)0);
                output.Write((short)1);
                output.Write((short)32);
                output.Write((int)frames.Length-offset);
                output.Write(6 + 16*sizes.Length + offset);
            }
            output.Write(frames.ToArray());
        }
    }
}
