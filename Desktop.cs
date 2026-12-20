using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Markup;
using System.Windows.Threading;

using Rect=System.Windows.Shapes.Rectangle;
using Win=System.Windows;
using IO=System.IO;

public class Row {
    public string src{get;set;} public string name{get;set;}
    public string display{get;set;} public string result{get;set;}
    public string label{get;set;} public string kind{get;set;}
    public string dim{get;set;} public string key{get;set;}
    public string note{get;set;} public string thumb{get;set;}
    public string error="";
    public int size{get;set;} public int[][] box{get;set;}
    public string Hint {get{return src+"\n"+note+(error==""?"":"\n"+error);}}
    public string Title {get{return String.IsNullOrEmpty(key)?name:key+"  ·  "+size+Path.GetExtension(name);}}
    public string Dimensions {get{return dim;}}
    public string StatusText {get{return error!=""?"导出失败":!String.IsNullOrEmpty(result)?"已导出":label;}}
    public string Tone {get{return error!=""?"#B73435":!String.IsNullOrEmpty(result)||kind=="pair"?"#00735C":kind=="solo"?"#A15509":kind=="fail"?"#B73435":"#566C78";}}
    public BitmapSource Thumbnail {get;set;}
}
public class Msg {
    public string @event{get;set;} public string text{get;set;}
    public int total{get;set;} public int n{get;set;}
    public List<Row> rows{get;set;} public string src{get;set;}
    public string path{get;set;} public string note{get;set;}
    public string info{get;set;} public string folder{get;set;} public string report{get;set;}
    public int count{get;set;} public int errors{get;set;}
    public bool stopped{get;set;}
}
partial class Desktop {
    readonly string dir,downloads;
    readonly JavaScriptSerializer read=new JavaScriptSerializer(){MaxJsonLength=Int32.MaxValue};
    readonly JavaScriptSerializer write=new JavaScriptSerializer(){MaxJsonLength=Int32.MaxValue};
    Process worker;
    readonly Window w;
    readonly ListBox queue;
    readonly string[] args;
    readonly string cancel;
    List<Row> rows=new List<Row>();
    string output,last="",lastError="",keep="";
    bool busy,closed,zoom,updating,aborting;
    string[] pending;
    Row current {get{return queue.SelectedItem as Row;}}
    T E<T>(string name) where T:FrameworkElement{return (T)w.FindName(name);}
    Button B(string name){return E<Button>(name);}
    RadioButton R(string name){return E<RadioButton>(name);}
    TextBlock T(string name){return E<TextBlock>(name);}
    bool Pairs {get{return E<CheckBox>("Pairs").IsChecked==true;}}
    int Size {get{return R("S1024").IsChecked==true?1024:R("S2048").IsChecked==true?2048:0;}}
    bool Eligible(Row r){return (r.kind=="pair"||(!Pairs&&r.kind=="solo"))&&(Size==0||r.size==Size);}
    static Visibility V(bool on){return on?Visibility.Visible:Visibility.Collapsed;}
    public Desktop(string temp,string parent,string[] paths,string downloadsRoot=null){
        downloads=downloadsRoot??Folders.Downloads();
        dir=temp;args=paths;cancel=Path.Combine(dir,"cancel");output=Path.Combine(downloads,"GettyBatch");
        using(var res=Assembly.GetExecutingAssembly().GetManifestResourceStream("Window.xaml"))
            w=(Window)XamlReader.Load(res);
        w.Width=Math.Min(w.Width,SystemParameters.WorkArea.Width-14);
        w.Height=Math.Min(w.Height,SystemParameters.WorkArea.Height-12);
        queue=E<ListBox>("Queue");
        SetDest();
        B("Add").Click+=(s,e)=>Choose();
        B("Choose").Click+=(s,e)=>Choose();
        B("Folder").Click+=(s,e)=>Browse(false);
        B("Change").Click+=(s,e)=>Browse(true);
        B("DefaultDest").Click+=(s,e)=>{
            output=Path.Combine(downloads,"GettyBatch");last="";SetDest();Availability();
        };
        B("Open").Click+=(s,e)=>Open(false);
        B("Logs").Click+=(s,e)=>Open(true);
        B("Clear").Click+=(s,e)=>Clear();
        B("Remove").Click+=(s,e)=>Remove();
        B("Previous").Click+=(s,e)=>Step(-1);
        B("Next").Click+=(s,e)=>Step(1);
        B("Zoom").Click+=(s,e)=>{zoom=!zoom;View();};
        B("Start").Click+=(s,e)=>Start();
        B("Help").Click+=(s,e)=>ShowGuide(!GuideOpen);
        B("Back").Click+=(s,e)=>ShowGuide(false);
        queue.PreviewMouseLeftButtonDown+=(s,e)=>{if(GuideOpen)ShowGuide(false);};
        queue.SelectionChanged+=(s,e)=>{if(!updating){if(GuideOpen)ShowGuide(false);DrawSelection();Availability();}};
        foreach(string n in new[]{"Original","Mark","Result"})R(n).Checked+=(s,e)=>{if(!updating)View();};
        foreach(string n in new[]{"All","S1024","S2048"})R(n).Checked+=(s,e)=>Availability();
        E<CheckBox>("Pairs").Click+=(s,e)=>Availability();
        w.PreviewDragOver+=(s,e)=>{
            bool ok=!busy&&e.Data.GetDataPresent(DataFormats.FileDrop);
            e.Effects=ok?DragDropEffects.Copy:DragDropEffects.None;
            E<Border>("DropMask").Visibility=V(ok);e.Handled=true;
        };
        w.PreviewDragLeave+=(s,e)=>{E<Border>("DropMask").Visibility=Visibility.Collapsed;};
        w.PreviewDrop+=(s,e)=>{
            E<Border>("DropMask").Visibility=Visibility.Collapsed;
            e.Handled=true;
            if(!busy&&e.Data.GetDataPresent(DataFormats.FileDrop))Add((string[])e.Data.GetData(DataFormats.FileDrop));
        };
        w.PreviewKeyDown+=(s,e)=>{
            if(e.Key==Key.F1){ShowGuide(!GuideOpen);e.Handled=true;return;}
            if(e.Key==Key.Escape&&GuideOpen){ShowGuide(false);e.Handled=true;return;}
            if(busy)return;
            if(Dest.IsKeyboardFocusWithin){
                if(e.Key==Key.Enter){CommitPath();e.Handled=true;}
                if(e.Key==Key.Escape){SetDest();e.Handled=true;}
                return;
            }
            if(e.Key==Key.Delete){Remove();e.Handled=true;}
            if(e.Key==Key.O&&Keyboard.Modifiers==ModifierKeys.Control){Choose();e.Handled=true;}
        };
        w.Closing+=(s,e)=>{
            if(busy){
                e.Cancel=true;
                if(!aborting&&MessageBox.Show(w,"当前任务尚未结束。要停止任务吗？已经保存的结果会保留。","GettyBatch",MessageBoxButton.YesNo)==MessageBoxResult.Yes)Start();
            }
        };
        w.Closed+=(s,e)=>closed=true;
        w.Loaded+=(s,e)=>{if(pending!=null){var p=pending;pending=null;Add(p);}};
        pending=args.Length==0?null:args;
        Availability();
    }
    bool GuideOpen {get{return E<Border>("Guide").Visibility==Visibility.Visible;}}
    void ShowGuide(bool show){
        E<Grid>("Workspace").Visibility=V(!show);
        E<Border>("Guide").Visibility=V(show);
        B("Help").Content=show?"收起说明":"使用说明";
        if(show){
            E<ScrollViewer>("GuideScroll").ScrollToTop();
            B("Back").Focus();
        }else if(E<Border>("Guide").IsKeyboardFocusWithin)B("Help").Focus();
    }
    void Notify(string s){MessageBox.Show(w,s,"GettyBatch 1.0",MessageBoxButton.OK,MessageBoxImage.Information);}
    void SetDest(){
        Dest.Text=Folders.Display(output,downloads);
        Dest.CaretIndex=Dest.Text.Length;
        Dest.ScrollToEnd();
        B("DefaultDest").Visibility=V(!String.Equals(Dest.Text.TrimEnd('\\'),Folders.DefaultLabel,StringComparison.OrdinalIgnoreCase));
    }
    void Choose(){
        var d=new Microsoft.Win32.OpenFileDialog{Title="添加 Getty 图片（可多选）",Multiselect=true,Filter="支持的图片|*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.tif;*.tiff|所有文件|*.*"};
        if(d.ShowDialog(w)==true)Add(d.FileNames);
    }
    TextBox Dest {get{return E<TextBox>("Destination");}}
    bool CommitPath(){
        try{
            var path=Folders.Resolve(Dest.Text,downloads);
            if(File.Exists(path))throw new IOException("这里需要文件夹路径，不能选文件。");
            if(path!=output){output=path;last="";SetDest();Availability();}
            else SetDest();
            return true;
        }catch(Exception ex){Notify("请检查保存位置。\n"+ex.Message);Dest.Focus();return false;}
    }
    void Browse(bool dest){
        try{
            string folder=dest?output:(current==null?downloads:Path.GetDirectoryName(current.src));
            string picked=Folders.Pick(w,folder,dest);
            if(picked==null)return;
            if(dest){output=picked;last="";SetDest();Availability();}
            else Add(new[]{picked});
        }catch(Exception ex){Notify("无法打开文件夹选择器。\n"+ex.Message);}
    }
    void Open(bool logs){
        if(!busy&&!CommitPath())return;
        string path=Directory.Exists(last)?last:output;
        if(logs)path=Path.Combine(path,"log");
        if(Directory.Exists(path))try{Process.Start(new ProcessStartInfo(path){UseShellExecute=true});}catch(Exception e){Notify(e.Message);}
        else Notify(logs?"当前保存位置还没有日志。":"输出目录还没有创建。");
    }
    void Step(int delta){
        if(rows.Count==0)return;
        queue.SelectedIndex=(queue.SelectedIndex+delta+rows.Count)%rows.Count;
        queue.ScrollIntoView(current);
    }
    void Add(IEnumerable<string> paths){
        if(busy)return;
        Scan(rows.Select(r=>r.src).Concat(paths).Distinct(StringComparer.OrdinalIgnoreCase).ToArray());
    }
    void Remove(){
        if(current==null||busy)return;
        var names=rows.Where(r=>r!=current).Select(r=>r.src).ToArray();
        if(names.Length>0)Scan(names);else Clear();
    }
    void Clear(){
        if(busy)return;
        rows=new List<Row>();queue.ItemsSource=rows;last="";
        FinishScan("");T("Status").Text="等待添加图片";
    }
    void Scan(string[] paths){
        keep=current==null?"":current.src;
        Begin(false);
        Send(new{cmd="scan",paths=paths});
    }
    void Start(){
        if(busy){
            if(!aborting){File.WriteAllText(cancel,"stop");aborting=true;B("Start").Content="正在停止…";B("Start").IsEnabled=false;}
            return;
        }
        if(!rows.Any(Eligible)||!CommitPath())return;
        Begin(true);
        Send(new{cmd="export",size=Size,paired=Pairs,@out=output});
    }
    void Begin(bool run){
        if(GuideOpen)ShowGuide(false);
        if(File.Exists(cancel))File.Delete(cancel);
        busy=true;aborting=false;
        T("Status").Text=run?"准备导出…":"准备读取…";
        E<ProgressBar>("Progress").Visibility=Visibility.Visible;
        E<ProgressBar>("Progress").IsIndeterminate=true;
        Availability();
    }
    void End(){
        busy=false;aborting=false;
        E<ProgressBar>("Progress").Visibility=Visibility.Hidden;
        E<ProgressBar>("Progress").IsIndeterminate=false;
        Availability();
    }
    void Availability(){
        E<FrameworkElement>("Inputs").IsEnabled=E<FrameworkElement>("Settings").IsEnabled=B("Choose").IsEnabled=!busy;
        B("Remove").IsEnabled=!busy&&current!=null;
        B("Clear").IsEnabled=!busy&&rows.Count>0;
        B("Open").IsEnabled=Directory.Exists(last)||Directory.Exists(output);
        B("Open").ToolTip=Folders.Display(Directory.Exists(last)?last:output,downloads);
        var logPath=Path.Combine(output,"log");
        B("Logs").IsEnabled=Directory.Exists(logPath);
        B("Logs").ToolTip=Folders.Display(logPath,downloads);
        E<StackPanel>("Tools").IsEnabled=current!=null&&!String.IsNullOrEmpty(current.display);
        int n=rows.Count(Eligible);
        B("Start").IsEnabled=busy?!aborting:n>0;
        B("Start").Content=busy?(aborting?"正在停止…":"停止任务"):(n>0?"开始处理  ·  "+n+" 张":"开始处理");
        if(!busy)T("Status").Text=rows.Count==0?"等待添加图片":rows.All(r=>r.kind=="ref")?"请添加 1024 或 2048 版":n==0?"没有符合条件的目标图":"保持原尺寸  ·  PNG";
    }
    static BitmapSource ImageOf(string file){
        if(String.IsNullOrEmpty(file))return null;
        using(var stream=File.OpenRead(file)){
            var img=new BitmapImage();
            img.BeginInit();img.CacheOption=BitmapCacheOption.OnLoad;img.StreamSource=stream;img.EndInit();
            img.Freeze();return img;
        }
    }
    void FinishScan(string note){
        T("Count").Text="图片列表  ·  "+rows.Count;
        T("Stats").Text=rows.Count==0?"612 参考图不单独导出":String.Format("三图 {4}  ·  双图 {0}  ·  单图 {1}  ·  参考 {2}  ·  跳过 {3}",rows.Count(x=>x.kind=="pair"&&x.label!="三图融合"),rows.Count(x=>x.kind=="solo"),rows.Count(x=>x.kind=="ref"),rows.Count(x=>x.kind=="skip"||x.kind=="fail"),rows.Count(x=>x.label=="三图融合"));
        E<StackPanel>("NoFiles").Visibility=V(rows.Count==0);
        updating=true;
        queue.ItemsSource=rows;
        queue.SelectedItem=rows.FirstOrDefault(r=>r.src==keep)??rows.FirstOrDefault(Eligible)??rows.FirstOrDefault();
        updating=false;
        if(current!=null)queue.ScrollIntoView(current);
        DrawSelection();End();
        if(!String.IsNullOrEmpty(note))Notify(note);
    }
    void DrawSelection(){
        updating=true;
        var r=current;
        R("Mark").IsEnabled=r!=null&&r.box.Length>0;
        R("Result").IsEnabled=r!=null&&!String.IsNullOrEmpty(r.result);
        if((R("Result").IsChecked==true&&!R("Result").IsEnabled)||(R("Mark").IsChecked==true&&!R("Mark").IsEnabled))R("Original").IsChecked=true;
        updating=false;View();
    }
    void View(){
        Row r=current;
        bool valid=r!=null&&!String.IsNullOrEmpty(r.display);
        E<Border>("Viewer").Visibility=V(valid);
        E<Grid>("Empty").Visibility=V(!valid);
        var pic=E<Image>("Photo");pic.Source=null;
        var canvas=E<Canvas>("Canvas");
        while(canvas.Children.Count>1)canvas.Children.RemoveAt(1);
        string line=r==null?"同时导入三版，优先反算 2048，用 1024 和 612 补足遮挡。":r.name+"   ·   "+(r.error!=""?r.error:r.note);
        T("Detail").Text=line;T("Detail").ToolTip=line;
        if(!valid)return;
        bool after=R("Result").IsChecked==true;
        try{
            var image=ImageOf(after?r.result:r.display);
            pic.Source=image;canvas.Width=pic.Width=image.PixelWidth;canvas.Height=pic.Height=image.PixelHeight;
            if(after)T("Detail").Text=r.label+"   ·   "+r.dim+"   ·   框外变化 0 像素   ·   "+Path.GetFileName(r.result);
            if(R("Mark").IsChecked==true)foreach(var a in r.box){
                var box=new Rect(){Width=a[2]-a[0],Height=a[3]-a[1],Stroke=Brushes.Orange,StrokeThickness=Math.Max(2,r.size/380),Fill=new SolidColorBrush(Color.FromArgb(26,255,163,23))};
                Canvas.SetLeft(box,a[0]);Canvas.SetTop(box,a[1]);canvas.Children.Add(box);
            }
            var scroll=E<ScrollViewer>("Scroll");
            var fit=E<Viewbox>("Fit");
            var source=PresentationSource.FromVisual(w);
            double dpi=source==null?1:source.CompositionTarget.TransformToDevice.M11;
            fit.Width=zoom?image.PixelWidth/dpi:Double.NaN;
            fit.Height=zoom?image.PixelHeight/dpi:Double.NaN;
            scroll.HorizontalScrollBarVisibility=scroll.VerticalScrollBarVisibility=zoom?ScrollBarVisibility.Auto:ScrollBarVisibility.Disabled;
            B("Zoom").Content=zoom?"适应窗口":"原大 100%";
        }catch(Exception e){T("Detail").Text="预览失败  "+e.Message;}
    }
    void Dispatch(Action action){
        if(!closed&&!w.Dispatcher.HasShutdownStarted)w.Dispatcher.BeginInvoke(action);
    }
    void Boot(){
        if(worker!=null&&!worker.HasExited)return;
        var info=new ProcessStartInfo(Path.Combine(dir,"python.exe"));
        info.UseShellExecute=false;info.CreateNoWindow=true;
        info.RedirectStandardInput=info.RedirectStandardOutput=info.RedirectStandardError=true;
        info.StandardOutputEncoding=info.StandardErrorEncoding=Encoding.UTF8;
        info.WorkingDirectory=dir;
        info.Arguments="-I -X utf8 -B worker.py";
        info.EnvironmentVariables["OPENBLAS_NUM_THREADS"]="1";
        var child=new Process(){StartInfo=info,EnableRaisingEvents=true};
        worker=child;
        child.ErrorDataReceived+=(s,e)=>{if(e.Data!=null)lastError=e.Data;};
        child.OutputDataReceived+=(s,e)=>{
            if(e.Data==null)return;
            try{
                Msg m=read.Deserialize<Msg>(e.Data);
                if(m.rows!=null)foreach(var row in m.rows){
                    try{row.Thumbnail=ImageOf(row.thumb);}catch{}
                }
                Dispatch(()=>Handle(m));
            }catch(Exception ex){Dispatch(()=>Problem(ex.Message));}
        };
        child.Exited+=(s,e)=>Dispatch(()=>{
            if(child==worker&&!closed){rows.Clear();FinishScan("");Notify("处理引擎已停止。请重新添加图片。\n"+lastError);}
        });
        child.Start();child.BeginOutputReadLine();child.BeginErrorReadLine();
    }
    void Problem(string message){End();Notify("任务未完成\n"+message);}
    void Send(object req){
        try{
            Boot();
            byte[] bytes=Encoding.UTF8.GetBytes(write.Serialize(req)+"\n");
            worker.StandardInput.BaseStream.Write(bytes,0,bytes.Length);
            worker.StandardInput.BaseStream.Flush();
        }catch(Exception e){Problem(e.Message);}
    }
    void Handle(Msg m){
        if(closed)return;
        switch(m.@event){
            case "progress":
                var bar=E<ProgressBar>("Progress");
                bar.IsIndeterminate=m.total==0;
                bar.Maximum=Math.Max(1,m.total);bar.Value=m.n;
                T("Status").Text=m.text+(m.total>0?"  "+m.n+" / "+m.total:"…");
                break;
            case "list":
                rows=m.rows;FinishScan(m.info);
                break;
            case "done":
                Row r=rows.FirstOrDefault(x=>x.src==m.src);
                if(r!=null){r.result=m.path;r.error=m.path==""?m.note:"";}
                break;
            case "finish":
                last=m.folder;updating=true;
                var sel=current;
                queue.Items.Refresh();
                queue.SelectedItem=(sel!=null&&Eligible(sel)&&!String.IsNullOrEmpty(sel.result))?sel:rows.FirstOrDefault(x=>Eligible(x)&&!String.IsNullOrEmpty(x.result))??sel;
                if(current!=null)queue.ScrollIntoView(current);
                updating=false;End();DrawSelection();
                if(R("Result").IsEnabled)R("Result").IsChecked=true;
                T("Status").Text=(m.stopped?"已停止 · ":"")+"已导出 "+m.count+" 张"+(m.errors>0?" · 失败 "+m.errors:"");
                if(m.errors>0)Notify("有 "+m.errors+" 张导出失败，请查看列表或日志文件 log\\"+m.report+"。");
                break;
            case "error":Problem(m.text);break;
        }
    }
    public int Run(){
        try{return Application.Current.Run(w);}
        finally{
            closed=true;
            if(worker!=null){
                try{worker.StandardInput.Close();worker.WaitForExit(5000);}catch{}
                worker.Dispose();
            }
        }
    }
}
