using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;

internal static class Folders {
    [DllImport("shell32.dll", CharSet=CharSet.Unicode, PreserveSig=false)]
    static extern void SHCreateItemFromParsingName(string path, IntPtr bind, ref Guid iid, [MarshalAs(UnmanagedType.Interface)] out IShellItem item);
    [DllImport("shell32.dll")]
    static extern int SHGetKnownFolderPath(ref Guid id,uint flags,IntPtr token,out IntPtr path);
    public static string Downloads() {
        var id=new Guid("374DE290-123F-4565-9164-39C4925E467B");
        IntPtr p=IntPtr.Zero;
        try {
            if(SHGetKnownFolderPath(ref id,0x4000,IntPtr.Zero,out p)==0 && p!=IntPtr.Zero)
                return Marshal.PtrToStringUni(p);
        } finally {if(p!=IntPtr.Zero)Marshal.FreeCoTaskMem(p);}
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),"Downloads");
    }
    // This alias is only a display/input shortcut. Never resolve it against the working directory.
    public const string DefaultLabel = @"Downloads\GettyBatch";
    public static string Display(string path,string downloads) {
        var prefix=downloads.TrimEnd('\\')+"\\";
        if(path.StartsWith(prefix,StringComparison.OrdinalIgnoreCase))
            return @"Downloads\"+path.Substring(prefix.Length);
        if(String.Equals(path.TrimEnd('\\'),downloads.TrimEnd('\\'),StringComparison.OrdinalIgnoreCase))
            return "Downloads";
        return path;
    }
    public static string Resolve(string text,string downloads) {
        string raw=Environment.ExpandEnvironmentVariables(text.Trim().Trim('"')).Replace('/','\\');
        int sep=raw.IndexOf('\\');
        var alias=sep<0?raw:raw.Substring(0,sep);
        if(String.Equals(alias,"Downloads",StringComparison.OrdinalIgnoreCase)||alias=="下载"){
            raw=downloads.TrimEnd('\\')+"\\"+(sep<0?"":raw.Substring(sep+1));
        }
        if(!((raw.Length>=3&&raw[1]==':'&&raw[2]=='\\')||raw.StartsWith(@"\\")))
            throw new IOException(@"请输入完整路径，或使用 Downloads\GettyBatch。");
        return Path.GetFullPath(raw);
    }
    [ComImport,Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem {
        void BindToHandler(); void GetParent();
        void GetDisplayName(uint kind,out IntPtr name);
    }
    [ComImport,Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileDialog {
        [PreserveSig] int Show(IntPtr parent);
        void SetFileTypes(); void SetFileTypeIndex(); void GetFileTypeIndex(); void Advise(); void Unadvise();
        void SetOptions(uint opts); void GetOptions(out uint opts);
        void SetDefaultFolder(IShellItem folder); void SetFolder(IShellItem folder);
        void GetFolder(); void GetCurrentSelection(); void SetFileName(); void GetFileName();
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
        void SetFileNameLabel(); void GetResult(out IShellItem result);
    }
    public static string Pick(Window owner,string folder,bool save) {
        Guid clsid=new Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7");
        var dialog=(IFileDialog)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid,true));
        IShellItem start=null,result=null;
        IntPtr psz=IntPtr.Zero;
        try {
            uint flags;
            dialog.GetOptions(out flags);
            // Folders only, file-system paths, existing directories, no change of current directory.
            dialog.SetOptions(flags|0x20|0x40|0x800|0x8);
            dialog.SetTitle(save?"选择 GettyBatch 保存位置":"添加图片文件夹");
            dialog.SetOkButtonLabel(save?"选择此文件夹":"添加文件夹");
            while(!String.IsNullOrEmpty(folder)&&!Directory.Exists(folder))folder=Path.GetDirectoryName(folder);
            if(!String.IsNullOrEmpty(folder)){
                var id=typeof(IShellItem).GUID;
                SHCreateItemFromParsingName(folder,IntPtr.Zero,ref id,out start);
                dialog.SetFolder(start);
            }
            int hr=dialog.Show(new WindowInteropHelper(owner).Handle);
            if(hr==unchecked((int)0x800704C7))return null;
            Marshal.ThrowExceptionForHR(hr);
            dialog.GetResult(out result);
            result.GetDisplayName(0x80058000,out psz);
            return Marshal.PtrToStringUni(psz);
        } finally {
            if(psz!=IntPtr.Zero)Marshal.FreeCoTaskMem(psz);
            if(result!=null)Marshal.ReleaseComObject(result);
            if(start!=null)Marshal.ReleaseComObject(start);
            Marshal.ReleaseComObject(dialog);
        }
    }
}