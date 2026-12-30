using System;
using System.IO;
using System.Media;
using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;

sealed class Worker : IDisposable {
    readonly SemaphoreSlim gate=new SemaphoreSlim(1);
    readonly JavaScriptSerializer codec=new JavaScriptSerializer{MaxJsonLength=16000000};
    readonly bool web;
    Process worker;
    public Worker(bool search){web=search;if(!search)Start();}
    void Start(){
        worker=Process.Start(new ProcessStartInfo(@"speech\python\python.exe","-X utf8 worker.py"+(web?" --web":"")){
            UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,
            StandardOutputEncoding=Encoding.UTF8});
    }
    public async Task<string> Run(string input,CancellationToken token){
        await gate.WaitAsync(token);
        try{
            if(worker==null||worker.HasExited)Start();
            // ASCII transport also works on Windows with a legacy console code page.
            string line=Regex.Replace(codec.Serialize(input),@"[^\x00-\x7f]",m=>"\\u"+((int)m.Value[0]).ToString("x4"));
            worker.StandardInput.WriteLine(line);
            var read=worker.StandardOutput.ReadLineAsync();
            if(await Task.WhenAny(read,Task.Delay(web?15000:45000,token))!=read){
                Dispose();token.ThrowIfCancellationRequested();throw new Exception("Worker timed out.");
            }
            var raw=await read;
            if(raw==null)throw new Exception("Worker exited. Check neural.ps1 setup.");
            var data=codec.Deserialize<string>(raw);
            if(data.StartsWith("ERROR ")||data.Length==0)throw new Exception(data.Length==0?"No results":data);
            return data;
        }finally{gate.Release();}
    }
    public async Task Speak(string text,Task previous,CancellationToken token){
        string audio=await Run(text,token);
        await previous;
        token.ThrowIfCancellationRequested();
        using(var data=new MemoryStream(Convert.FromBase64String(audio)))
        using(var player=new SoundPlayer(data))
        using(token.Register(player.Stop)){
            await Task.Run(()=>player.PlaySync(),token);
        }
    }
    public void Dispose(){
        if(worker!=null){if(!worker.HasExited)worker.Kill();worker.Dispose();worker=null;}
    }
}

partial class Voice {
    readonly Worker voice=new Worker(false), search=new Worker(true);
    readonly CheckBox web=new CheckBox{Checked=true};
    static string DockerArgs(string text){
        string q=text.ToLowerInvariant().Trim().TrimEnd('.','?','!');
        if(!q.Contains("docker"))return null; q=Regex.Replace(q,@"^(?:could you |can you |would you )?(?:please )?","");
        if(!Regex.IsMatch(q,@"\b(start|stop|restart)\b") && Regex.IsMatch(q,@"\b(images|image list)\b"))return "images";
        if(!Regex.IsMatch(q,@"\b(start|stop|restart)\b") && Regex.IsMatch(q,@"\b(ps|list|show|running|status|which|what)\b")&&
           Regex.IsMatch(q,@"\b(ps|containers?|running|status)\b"))return "ps -a";
        var m=Regex.Match(q,@"^(?:please )?(?:docker )?(start|stop|restart) (?:the )?(?:docker )?(?:container )?(?:named )?([a-z0-9][a-z0-9_.-]{0,62})$");
        return m.Success?m.Groups[1].Value+" "+m.Groups[2].Value:null;
    }
    async Task<string> Tool(string question,CancellationToken token){
        var args=DockerArgs(question);
        if(args!=null){
            var path=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),@"Docker\Docker\resources\bin\docker.exe");
            if(!File.Exists(path))return "Docker Desktop is not installed yet.";
            if(args!="ps -a"&&args!="images"&&MessageBox.Show(this,"Run docker "+args+" on Docker Desktop?","Confirm change",MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return "Cancelled.";
            status.Text="Docker   /   "+args;
            using(var p=Process.Start(new ProcessStartInfo(path,"--context desktop-linux "+args){CreateNoWindow=true,UseShellExecute=false,RedirectStandardOutput=true,RedirectStandardError=true})){
                var output=p.StandardOutput.ReadToEndAsync();var errors=p.StandardError.ReadToEndAsync();
                using(token.Register(()=>{try{if(!p.HasExited)p.Kill();}catch(InvalidOperationException){}})){
                    if(!await Task.Run(()=>p.WaitForExit(30000))){p.Kill();return "Docker timed out.";}
                    token.ThrowIfCancellationRequested();
                    var result=p.ExitCode==0?await output:"Failed: "+await errors;
                    return "docker "+args+"\n"+result.Substring(0,Math.Min(3000,result.Length));
                }
            }
        }
        var app=Regex.Match(question,@"^(?:please )?(?:open|launch) (calculator|notepad)[.!?]?$",RegexOptions.IgnoreCase);
        if(app.Success){
            string name=app.Groups[1].Value.ToLowerInvariant();
            Process.Start(Path.Combine(Environment.SystemDirectory,name=="calculator"?"calc.exe":"notepad.exe"));
            return "Launched "+name;
        }
        bool explicitSearch=Regex.IsMatch(question,@"\b(search|google|browse|look up|check online|web search)\b",RegexOptions.IgnoreCase);
        if(Regex.IsMatch(question,@"\b(offline|do not search|don.t search|without searching)\b",RegexOptions.IgnoreCase))return null;
        if(!explicitSearch&&!Regex.IsMatch(question,@"\b(latest|today.s news|weather|current price|stock price|news today|live score|who is currently)\b",RegexOptions.IgnoreCase))return null;
        if(!web.Checked)return "Web search is disabled.";
        status.Text="Searching the web...";
        string query=Regex.Replace(question,@"^(?:please )?(?:search (?:the )?(?:web|internet)(?: for)?|google|look up|web search)\s+","",RegexOptions.IgnoreCase);
        return await search.Run(query,token);
    }
}
