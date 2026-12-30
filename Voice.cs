using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Net.Http;

using System.Speech.Synthesis;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

class Voice : Form {
    const string Preferred = "qwen4-35b-agent:latest";
    static readonly HttpClient http = new HttpClient(new HttpClientHandler {
        UseProxy=false, AllowAutoRedirect=false
    }) { BaseAddress=new Uri("http://127.0.0.1:11434/api/"), Timeout=TimeSpan.FromMinutes(4) };
    static readonly JavaScriptSerializer json = new JavaScriptSerializer();
    static readonly Color mint=Color.FromArgb(111,234,195), ink=Color.FromArgb(15,23,34);
    readonly Label status=new Label();
    readonly ComboBox models=new ComboBox();
    readonly RichTextBox log=new RichTextBox();
    readonly Button mic=new Button(), stop=new Button(), clear=new Button(), send=new Button();
    readonly TextBox input=new TextBox();
    readonly SpeechSynthesizer speaker=new SpeechSynthesizer();
    readonly List<object> history=new List<object>();
        Capture capture;
    int session;
    readonly System.Windows.Forms.Timer poll=new System.Windows.Forms.Timer{Interval=50};
    readonly ProgressBar meter=new ProgressBar();
    CancellationTokenSource turn;
    bool active;

    [STAThread] static void Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if(args.Length==1 && args[0].StartsWith("--test")){
            try { Test(args[0]=="--test-small"?"qwen3.5:9b":Preferred).GetAwaiter().GetResult(); }
            catch(Exception e){File.WriteAllText("check.log",e.ToString()); Environment.ExitCode=1;}
            return;
        }
        Application.Run(new Voice());
    }
    static async Task<List<string>> Installed(){
        var list=new List<string>();
        dynamic data=json.DeserializeObject(await http.GetStringAsync("tags"));
        foreach(dynamic item in data["models"]){
            string name=item["name"];
            if(name.IndexOf("cloud",StringComparison.OrdinalIgnoreCase)>=0) continue;
            dynamic info=json.DeserializeObject(await (await http.PostAsync("show",Body(new {model=name}))).EnsureSuccessStatusCode().Content.ReadAsStringAsync());
            if(!info.ContainsKey("remote_host") && !info.ContainsKey("remote_model") && info.ContainsKey("model_info") && info["model_info"].Count>0) list.Add(name);
        }
        if(list.Count==0) throw new Exception("No local models found.");
        return list;
    }
    static StringContent Body(object value){return new StringContent(json.Serialize(value),Encoding.UTF8,"application/json");}
    static async Task Chat(string model,List<object> messages,Action<string> emit,CancellationToken token){
        using(var req=new HttpRequestMessage(HttpMethod.Post,"chat")){
            req.Content=Body(new {model,messages,stream=true,think=(object)(model.StartsWith("qwen") ? (object)false : null),options=new {num_ctx=4096,num_predict=384}});
            using(var res=await http.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,token)){
                if(!res.IsSuccessStatusCode) throw new Exception(await res.Content.ReadAsStringAsync());
                using(token.Register(()=>res.Dispose()))
                using(var reader=new StreamReader(await res.Content.ReadAsStreamAsync())){
                    while(true){
                        string line=await reader.ReadLineAsync();
                        token.ThrowIfCancellationRequested();
                        if(line==null) throw new Exception("Ollama disconnected.");
                        dynamic part=json.DeserializeObject(line);
                        if(part.ContainsKey("error")) throw new Exception(part["error"]);
                        string text=part["message"]["content"];
                        if(text.Length>0) emit(text);
                        if(part["done"]) return;
                    }
                }
            }
        }
    }
    static async Task Test(string chosen){
        string heard;
        
        using(var s=new SpeechSynthesizer())
        using(var wav=new MemoryStream()){
            s.SetOutputToWaveStream(wav);
            s.Speak("What is the weather like today");
            s.SetOutputToNull();
            wav.Position=0;
            heard=global::Capture.Transcribe(wav.ToArray());
            
            if(!heard.ToLower().Contains("weather"))throw new Exception("Unexpected transcription: "+heard);
        }
        File.WriteAllText("check.log","Whisper: "+heard);
        var names=await Installed();
        File.AppendAllText("check.log"," Models: "+string.Join(", ",names));
        if(!names.Contains(chosen)) throw new Exception("Default missing");
        string answer="";
        await Chat(chosen,new List<object>{new {role="user",content="Reply with only the word Hello."}},x=>answer+=x,CancellationToken.None);
        File.AppendAllText("check.log"," Reply: "+answer);
        if(answer=="" || heard=="no recognition") throw new Exception("Empty result");
    }
    void Place(Control c,string text,int x,int y,int w,int h,AnchorStyles anchor){
        Controls.Add(c);
        c.Text=text; c.SetBounds(x,y,w,h); c.Anchor=anchor;
        if(c is Button){
            var b=(Button)c;
            b.FlatStyle=FlatStyle.Flat; b.FlatAppearance.BorderSize=0;
            b.BackColor=Color.FromArgb(40,56,73); b.Cursor=Cursors.Hand;
        }
    }
    public Voice(){
        Text="LocalVoice"; BackColor=ink; ForeColor=Color.White;
        Font=new Font("Segoe UI",11); ClientSize=new Size(720,620);
        MinimumSize=new Size(710,550); StartPosition=FormStartPosition.CenterScreen;
        var tl=AnchorStyles.Top|AnchorStyles.Left;
        var tr=AnchorStyles.Top|AnchorStyles.Right;
        var bl=AnchorStyles.Bottom|AnchorStyles.Left;
        var br=AnchorStyles.Bottom|AnchorStyles.Right;
        var title=new Label {Font=new Font("Segoe UI",20,FontStyle.Bold)};
        Place(title,"LocalVoice",24,18,235,48,tl);
        Place(models,"",345,29,350,32,tr);
        models.DropDownStyle=ComboBoxStyle.DropDownList;
        models.SelectedIndexChanged+=delegate {history.Clear(); log.Clear();};
        Place(status,"Connecting to Ollama...",27,77,665,48,tl|tr);
        status.ForeColor=mint;
        Place(meter,"",27,114,665,8,tl|tr); poll.Tick+=Poll; Place(log,"",26,130,668,333,tl|br);
        log.ReadOnly=true; log.BorderStyle=BorderStyle.None; log.DetectUrls=false;
        log.BackColor=Color.FromArgb(23,34,48); log.ForeColor=Color.WhiteSmoke;
        log.Font=new Font("Segoe UI",12);
        Place(input,"",26,488,560,34,bl|br);
        input.Font=new Font("Segoe UI",13);
        Place(send,"Send",598,484,96,38,br);
        Place(mic,"Start voice",26,546,250,48,bl);
        mic.BackColor=mint; mic.ForeColor=ink;
        Place(stop,"Interrupt",288,546,143,48,bl);
        Place(clear,"New chat",551,546,143,48,br);
        AcceptButton=send;
        send.Click+=delegate{if(input.Text.Trim().Length>0){string q=input.Text.Trim();input.Clear();Ask(q);}};
        clear.Click+=delegate{history.Clear();log.Clear();};
        mic.Click+=delegate{
            if(models.Items.Count==0){Connect();return;}
            if(active){active=false;Cancel();}else{active=true;Listen();}
        };
        stop.Click+=delegate{Cancel();if(active)Listen();};
        FormClosing+=delegate{active=false;Cancel();speaker.Dispose();};
        Shown+=delegate{Connect();};
    }
    async void Connect(){
        mic.Enabled=send.Enabled=stop.Enabled=false;
        try{
            var names=await Installed();
            models.Items.AddRange(names.ToArray());
            models.SelectedIndex=names.Contains("qwen3.5:9b") ? names.IndexOf("qwen3.5:9b") : Math.Max(0,names.IndexOf(Preferred));
            Ready("On device   /   Start voice or type a message"); if(Array.IndexOf(Environment.GetCommandLineArgs(),"--listen")>=0){active=true;Listen();}
        }catch(Exception e){status.Text="Check Ollama and retry. "+e.Message;mic.Text="Retry";mic.Enabled=true;}
    }
    void Ready(string label){
        status.Text=label; mic.Text=active?"End voice":"Start voice";
        mic.Enabled=active||turn==null;
        stop.Enabled=turn!=null;
        models.Enabled=clear.Enabled=!active&&turn==null;
        send.Enabled=input.Enabled=turn==null;
    }
    void Silence(){
        session++;poll.Stop();meter.Value=0;var old=capture;capture=null;
        if(old!=null){old.Dispose();}
    }
    void Cancel(){
        Silence();
        var old=turn;turn=null; if(old!=null)Write("\n\n",Color.White);
        if(old!=null){old.Cancel();speaker.SpeakAsyncCancelAll();}
        Ready("Microphone off");
    }
    void Listen(){
        try{
            capture=new Capture();
            poll.Start();
            Ready("Listening   /   Speak, then pause");
        }catch(Exception e){active=false;Silence();Ready(e.Message);}
    }
    async void Poll(object sender,EventArgs args){
        if(capture==null)return;
        int id=session;
        try{
            var clip=capture.Poll();
            meter.Value=Math.Min(100,capture.Level/10);
            if(capture.Speaking)status.Text="Hearing speech   /   Pause to send";
            if(clip==null)return;
            Silence();id=session;
            Ready("Transcribing on this computer...");
            string words=await Task.Run(()=>global::Capture.Decode(clip));
            if(session!=id||!active)return;
            if(words.Length==0||words.StartsWith("[")||words.StartsWith("(")){
                Listen();if(active)status.Text="Listening   /   No clear words detected";return;
            }
            Ask(words);
        }catch(Exception e){if(session==id){active=false;Silence();Ready(e.Message);}}
    }
    void Write(string text,Color color){
        log.SelectionStart=log.TextLength;log.SelectionLength=0;
        log.SelectionColor=color;log.AppendText(text);log.ScrollToCaret();
    }
    async void Ask(string question){
        Silence();
        var current=turn=new CancellationTokenSource(TimeSpan.FromMinutes(5));
        Ready("Thinking   /   The first reply may take longer");
        Write("  YOU\n",mint);Write("  "+question+"\n\n",Color.White);
        Write("  LOCALVOICE\n  ",Color.LightSkyBlue);
        var messages=new List<object>{new {role="system",content="You are LocalVoice, an offline conversational assistant. Reply naturally in plain spoken English. Default to one to three short sentences. Avoid markdown. You have no tools or internet."}};
        messages.AddRange(history);
        var user=new {role="user",content=question};messages.Add(user);
        string answer="",pending=""; Prompt last=null;
        try{
            await Chat(models.Text,messages,delegate(string token){
                if(turn!=current)return;
                answer+=token;pending+=token;Write(token,Color.WhiteSmoke);
                if(pending.Trim().Length>8 && ".!?".Contains(pending.TrimEnd().Substring(pending.TrimEnd().Length-1))){
                    status.Text="Speaking   /   Microphone paused";
                    last=speaker.SpeakAsync(pending);pending="";
                }
            },current.Token);
            if(turn!=current)return;
            if(answer.Trim()=="")throw new Exception("Empty response. Try another model.");
            history.Add(user);history.Add(new {role="assistant",content=answer});
            if(history.Count>12)history.RemoveRange(0,2);
            status.Text="Speaking   /   Microphone paused";
            if(pending.Trim().Length>0)last=speaker.SpeakAsync(pending);
            do {await Task.Delay(200,current.Token);}while(last!=null && !last.IsCompleted);
            Write("\n\n",Color.White);
            turn=null;
            if(active)Listen();else{Ready("Microphone off");input.Focus();}
        }catch(Exception e){
            if(turn!=current)return;
            string reason=current.IsCancellationRequested?"Response timed out.":e.Message;active=false;Cancel();Ready(reason);
        }finally{current.Dispose();}
    }
}
