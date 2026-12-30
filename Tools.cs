using System;
using System.IO;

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
    readonly bool sinhala;
    public Worker(bool search,bool si=false){web=search;sinhala=si;if(!search&&!si)Start();}
    void Start(){
        worker=Process.Start(new ProcessStartInfo(@"speech\python\python.exe",sinhala?"-X utf8 sinhala.py":"-X utf8 worker.py"+(web?" --web":"")){
            UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,
            StandardOutputEncoding=Encoding.UTF8});
    }
    public async Task<string> Run(string input,CancellationToken token){
        await gate.WaitAsync(token);
        try{
            if(worker==null||worker.HasExited)Start();
            // ASCII transport also works on Windows with a legacy console code page.
            string line=Regex.Replace(codec.Serialize(input),@"[^\x00-\x7f]",m=>"\\u"+((int)m.Value[0]).ToString("x4"));
            await worker.StandardInput.WriteLineAsync(line);
            var read=worker.StandardOutput.ReadLineAsync();
            if(await Task.WhenAny(read,Task.Delay(web?35000:sinhala?90000:45000,token))!=read){
                Dispose();token.ThrowIfCancellationRequested();throw new Exception("Worker timed out.");
            }
            var raw=await read;
            if(raw==null)throw new Exception("Worker exited. Check neural.ps1 setup.");
            var data=codec.Deserialize<string>(raw);
            if(data.StartsWith("ERROR ")||data.Length==0)throw new Exception(data.Length==0?"No results":data);
            return data;
        }finally{gate.Release();}
    }
    public void Dispose(){
        if(worker!=null){if(!worker.HasExited)worker.Kill();worker.Dispose();worker=null;}
    }
}

partial class Voice {
    readonly Worker voice=new Worker(false), search=new Worker(true), siVoice=new Worker(false,true);
    bool Sinhala { get {return language.SelectedIndex==1;} }
    Worker Speaker { get {return Sinhala?siVoice:voice;} }
    readonly CheckBox web=new CheckBox{Checked=true};
    bool hasPages;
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
        var args=Regex.IsMatch(question,@"https?://",RegexOptions.IgnoreCase)?null:DockerArgs(question);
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
        if(Regex.IsMatch(question,@"\b(offline|do not search|don.t search|without searching|no web)\b",RegexOptions.IgnoreCase))return null;
        bool direct=Regex.IsMatch(question,@"https?://",RegexOptions.IgnoreCase);
        bool follow=hasPages && !direct && Regex.IsMatch(question,
            @"\b(tell me more|go deeper|dig deeper|expand on|more detail|that (story|page|source|report|article|link)|those (stories|sources|articles)|(?:first|second|third|fourth) (?:source|link|article|story|page)|(?:source|link|article|story|page) (?:number )?(?:one|two|three|four|[1-4])|what else (did|does)|according to (it|them)|read (it|that|the article|the links|the pages|the web pages)|what (does|did) (it|the article) say|compare (them|the sources|the articles)|summari[sz]e (it|that|them))\b",RegexOptions.IgnoreCase);
        if(!direct&&!follow&&!(Sinhala && Regex.IsMatch(question,"පුවත්|ප්‍රවෘත්ති|ප්රවෘත්ති|කාලගුණ|අන්තර්ජාල|සොයන්න|සොයලා|හොයලා|පර්යේෂණ"))&&!Regex.IsMatch(question,@"\b(search|google|browse|research|investigate|look up|check online|web search|find online|check the web|check the internet|read the news|read about|what.s happening|headlines|news|top stories|current events|latest|weather|current price|stock price|live score|who is currently|fact.check|find sources)\b",RegexOptions.IgnoreCase))return null;
        if(!web.Checked)return "Web search is disabled.";
        status.Text=follow?"Reading saved pages...":direct?"Reading web pages...":"Searching and reading sources...";
        string query=Regex.Replace(question,@"^(?:(?:can|could|would) you )?(?:please )?(?:search (?:the )?(?:web|internet)(?: for)?|google|look up|web search|research|investigate)\s+","",RegexOptions.IgnoreCase);
        string research=await search.Run((follow?"FOLLOW\n":"NEW\n")+query,token);
        if(!follow)hasPages=research.StartsWith("Pages read");
        return research;
    }
}
