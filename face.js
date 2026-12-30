// Inspect a 32 ms window centred on the sample leaving the speakers.
// Three low-pass filters estimate vowel openness, rounding and sibilance.
function articulation(buffer,seconds){
 const rate=buffer.sampleRate, pcm=buffer.getChannelData(0);
 const start=Math.max(0,Math.floor((seconds-.016)*rate));
 const end=Math.min(pcm.length,start+Math.floor(.032*rate));
 if(seconds<0||start>=end)return [0,0,0];
 const a=1-Math.exp(-2*Math.PI*450/rate), b=1-Math.exp(-2*Math.PI*1200/rate), c=1-Math.exp(-2*Math.PI*3200/rate);
 let l=0,m=0,h=0,energy=0,low=0,body=0,bright=0,hiss=0;
 for(let i=start;i<end;i++){
  const x=pcm[i]; l+=a*(x-l);m+=b*(x-m);h+=c*(x-h);
  energy+=x*x;low+=l*l;body+=(m-l)**2;bright+=(h-m)**2;hiss+=(x-h)**2
 }
 const clamp=x=>Math.max(0,Math.min(1,x));
 const strength=clamp((Math.sqrt(energy/(end-start))-.004)*13);
 if(!strength)return [0,0,0];
 const vowel=body/(low+body+.000001);
 const round=clamp(1.25-2.4*bright/(body+bright+.000001));
 const teeth=clamp(1.65*hiss/energy);
 return [Math.sqrt(strength)*(.46+.78*vowel)*(1-.75*teeth),round*Math.sqrt(strength),teeth*Math.sqrt(strength)]
}
let playback=null;
function drawMouth(open,round,teeth){
 const width=25+5*open-13*round+4*teeth;
 const height=27*open+3*teeth, rise=4*(1-open)-2*round;
 const left='M'+(-width)+' '+(-rise),right=width+' '+(-rise);
 const top=left+' Q0 '+(-height*.54+rise)+' '+right;
 $('lower').setAttribute('d',top+' Q0 '+(height*1.5+rise+9)+' '+(-width)+' '+(-rise));
 $('mouth').setAttribute('d',top+' Q0 '+(height*1.5+rise)+' '+(-width)+' '+(-rise)+'Z');
 $('teeth').setAttribute('d','M-36 -24H36V-5 Q0 '+(7+teeth*7-open*5)+' -36 -5Z');
 $('tongue').setAttribute('cy',height*.7+6);
 const chin=300+open*8;
 $('jaw').setAttribute('d','M91 176Q91 81 180 85Q269 81 269 176L264 222C260 270 211 '+chin+' 180 '+chin+'C149 '+chin+' 100 270 96 222Z');
}
let previousFrame=0,pose=[0,0,0],blinkAt=1800;
function animateFace(t){
 requestAnimationFrame(animateFace);
 if(t-previousFrame<15)return;
 const dt=Math.min(.12,(t-previousFrame)/1000); previousFrame=t;
 let target=[0,0,0];
 if(playback){
  const stamp=ctx.getOutputTimestamp?.();
  const clock=stamp?.performanceTime ? stamp.contextTime+(performance.now()-stamp.performanceTime)/1000 : ctx.currentTime-(ctx.outputLatency||0);
  target=articulation(playback.buffer,clock-playback.at+.025)
 }
 pose=pose.map((v,i)=>v+(target[i]-v)*(1-Math.exp(-dt*(target[i]>v?42:31))));
 drawMouth(...pose);
 if(t>blinkAt+165)blinkAt=t+2400+Math.random()*3600;
 const blink=Math.max(.05,1-Math.max(0,1-Math.abs(t-blinkAt-75)/75));
 $('eyes').setAttribute('transform','translate(0 197) scale(1 '+blink+') translate(0 -197)');
 const motion=matchMedia('(prefers-reduced-motion: reduce)').matches?0:1;
 const nod=motion*(Math.sin(t*.0017)*2+pose[0]*2);
 $('brows').setAttribute('transform','translate(0 '+(-pose[0]*4-(active&&!busy?2:0))+')');
 $('head').setAttribute('transform','translate(0 '+nod+') rotate('+(motion*Math.sin(t*.0011)*1.6)+' 180 275)');
 $('halo').setAttribute('stroke-width',1+pose[0]*5);
 $('halo').setAttribute('opacity',.35+pose[0]*.6);
}
requestAnimationFrame(animateFace);
