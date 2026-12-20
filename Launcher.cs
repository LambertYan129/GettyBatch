using System;
using System.IO;
using System.Text;
using System.Reflection;
using System.Diagnostics;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Linq;

[assembly: AssemblyTitle("GettyBatch")]
[assembly: AssemblyProduct("GettyBatch")]
[assembly: AssemblyDescription("本地图片批处理")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]
[assembly: AssemblyInformationalVersion("1.0")]

class Launcher {
    static string Quote(string v) {
        StringBuilder b=new StringBuilder("\"");
        int n=0;
        foreach (char c in v) {
            if (c=='\\') {n++;continue;}
            if (c=='"') b.Append('\\',n*2+1);
            else b.Append('\\',n);
            n=0;
            b.Append(c);
        }
        return b.Append('\\',n*2).Append('"').ToString();
    }
    static void Extract(string exe,string dest) {
        byte[] bytes;
        using (var f=File.OpenRead(exe)) {
            int n=PAYLOAD_COUNT;
            f.Seek(-n,SeekOrigin.End);
            using (var rd=new BinaryReader(f)) bytes=rd.ReadBytes(n);
        }
        using(var hash=SHA256.Create()) {
            string got=BitConverter.ToString(hash.ComputeHash(bytes)).Replace("-","");
            if(got!="PAYLOAD_HASH") throw new InvalidDataException("程序文件不完整，请重新复制。");
        }
        using(var zip=new ZipArchive(new MemoryStream(bytes),ZipArchiveMode.Read)) {
            foreach(var file in zip.Entries) {
                string p=Path.GetFullPath(Path.Combine(dest,file.FullName));
                if(!p.StartsWith(dest+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("路径无效");
                Directory.CreateDirectory(Path.GetDirectoryName(p));
                using(var src=file.Open())
                using(var output=new FileStream(p,FileMode.CreateNew,FileAccess.Write)) src.CopyTo(output);
            }
        }
    }
    [STAThread]
    static int Main(string[] args) {
        string exe=Assembly.GetExecutingAssembly().Location;
        string temp=Path.Combine(Path.GetTempPath(),"GettyBatch-"+Guid.NewGuid().ToString("N"));
        try {
            var app=new System.Windows.Application();
            Directory.CreateDirectory(temp);
            Extract(exe,temp);
            return new Desktop(temp,Path.GetDirectoryName(exe),args).Run();
        } catch(Exception e) {
            System.Windows.MessageBox.Show(e.GetBaseException().Message,"GettyBatch 启动失败");
            return 1;
        } finally {
            try{if(Directory.Exists(temp))Directory.Delete(temp,true);}catch{}
        }
    }
}