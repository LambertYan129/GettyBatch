using System;
using System.IO;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
class IconBuilder {
 static void Main(string[] args){
  using(var b=new Bitmap(128,128,PixelFormat.Format32bppArgb))
  using(var g=Graphics.FromImage(b))
  using(var p=new GraphicsPath())
  using(var pen=new Pen(Color.White,6))
  using(var fill=new SolidBrush(Color.FromArgb(0,121,102)))
  using(var dot=new SolidBrush(Color.FromArgb(162,247,212))){
   g.SmoothingMode=SmoothingMode.AntiAlias;
   p.AddArc(3,3,50,50,180,90);p.AddArc(75,3,50,50,270,90);
   p.AddArc(75,75,50,50,0,90);p.AddArc(3,75,50,50,90,90);p.CloseFigure();g.FillPath(fill,p);
   pen.StartCap=pen.EndCap=LineCap.Round;pen.LineJoin=LineJoin.Round;
   g.DrawLines(pen,new[]{new Point(25,79),new Point(25,28),new Point(83,28)});
   g.DrawRectangle(pen,42,45,62,55);
   g.DrawLines(pen,new[]{new Point(43,88),new Point(64,67),new Point(82,85),new Point(91,76),new Point(104,88)});
   g.FillEllipse(dot,80,54,12,12);
   using(var m=new MemoryStream()){
    b.Save(m,ImageFormat.Png);
    using(var w=new BinaryWriter(File.Create(args[0]))){
     w.Write((short)0);w.Write((short)1);w.Write((short)1);
     w.Write((byte)128);w.Write((byte)128);w.Write((short)0);w.Write((short)1);w.Write((short)32);w.Write((int)m.Length);w.Write(22);w.Write(m.ToArray());
    }
   }
  }
 }
}