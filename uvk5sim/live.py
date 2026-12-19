"""Live view: emulator thread + tiny HTTP server (stdlib only). Open http://localhost:8080"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PAGE = r"""<!doctype html><meta charset=utf-8><title>UV-K5 Emulator</title>
<style>
body{font:14px system-ui;background:#222;color:#ddd;margin:16px}
#wrap{display:flex;gap:24px;flex-wrap:wrap;align-items:flex-start}
canvas{border:8px solid #111;border-radius:6px;image-rendering:pixelated;background:#9bbe46;width:512px;height:256px}
.pad{display:grid;grid-template-columns:repeat(3,64px);gap:6px}
button{height:40px;border:0;border-radius:6px;background:#444;color:#eee;font-size:15px;cursor:pointer}
button:active,button.on{background:#c60}
fieldset{border:1px solid #555;margin:0 0 12px;padding:8px}
#info{font:12px monospace;color:#999;margin-top:8px}
</style>
<div id=wrap>
<div><canvas id=lcd width=128 height=64></canvas><div id=info></div></div>
<div>
<fieldset><legend>Tasten (PC: Ziffern, Enter=MENU, Pfeile, Esc=EXIT, * #, Leertaste=PTT)</legend>
<div class=pad id=pad></div></fieldset>
<fieldset><legend>Empfang</legend>
RSSI <input id=rssi type=range min=-130 max=-40 value=-120 style="width:200px"> <span id=rv>Rauschen</span><br><br>
5-Ton <input id=code value=12345 size=6> <input id=dbm value=-60 size=4> dBm <button id=zsend style="width:80px">senden</button>
</fieldset>
<fieldset><legend>Audio-Eingang (5-Ton-Decoder im Browser)</legend>
<select id=dev style="width:260px"><option value="">(Eingang wählen)</option></select>
<button id=ast style="width:80px">Start</button><br><br>
<input type=file id=wav accept="audio/*"> <button id=wplay style="width:80px">Abspielen</button><br><br>
Pegel <meter id=lvl min=-80 max=0 value=-80 style="width:180px"></meter> <span id=lv></span><br>
Erkannt: <b id=det style="font-size:18px">-</b>
</fieldset></div></div>
<script>
const keys=[["MENU","MENU"],["UP","▲"],["EXIT","EXIT"],["1","1"],["2","2"],["3","3"],["4","4"],["5","5"],["6","6"],["7","7"],["8","8"],["9","9"],["STAR","*"],["0","0"],["F","#"],["SIDE1","S1"],["DOWN","▼"],["PTT","PTT"]];
const pad=document.getElementById('pad');
function send(path){fetch(path,{method:'POST'});}
for(const [k,l] of keys){const b=document.createElement('button');b.textContent=l;b.id='k'+k;
 const dn=()=>send('/key?name='+k+'&down=1'),up=()=>send('/key?name='+k+'&down=0');
 b.onmousedown=dn;b.onmouseup=up;b.onmouseleave=e=>{if(e.buttons)up()};b.ontouchstart=e=>{e.preventDefault();dn()};b.ontouchend=up;pad.append(b);}
const map={Enter:"MENU",ArrowUp:"UP",ArrowDown:"DOWN",Escape:"EXIT","*":"STAR","#":"F"," ":"PTT"};
for(let d=0;d<10;d++)map[""+d]=""+d;
const held=new Set();
addEventListener('keydown',e=>{if(e.target.tagName=='INPUT')return;const k=map[e.key];if(!k||held.has(k))return;held.add(k);send('/key?name='+k+'&down=1');e.preventDefault();});
addEventListener('keyup',e=>{const k=map[e.key];if(!k||!held.has(k))return;held.delete(k);send('/key?name='+k+'&down=0');});
rssi.oninput=()=>{rv.textContent=rssi.value+' dBm';send('/rssi?v='+rssi.value);};
rv.onclick=()=>{rv.textContent='Rauschen';send('/rssi?v=off');};
zsend.onclick=()=>send('/zvei?code='+encodeURIComponent(code.value)+'&dbm='+dbm.value);

// ---- Audio input: ZVEI-1 tone decoder (Goertzel), feeds the emulated BK4819 ----
const FREQ=[1060,1160,1270,1400,1530,1670,1830,2000,2200,2400,2600];
const SYM="1234567890R";
let actx=null,srcNode=null,stream=null,proc=null,lastRssi=0,lastTone=0,audioOn=false,detHist="";
async function listDevices(){
 try{const t=await navigator.mediaDevices.getUserMedia({audio:true});t.getTracks().forEach(x=>x.stop());}catch(e){det.textContent='Mikrofon-Zugriff verweigert';}
 const ds=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind=='audioinput');
 dev.innerHTML='';for(const d of ds){const o=document.createElement('option');o.value=d.deviceId;o.textContent=d.label||d.deviceId;dev.append(o);}
}
if(navigator.mediaDevices)listDevices();
function goertzel(buf,f,fs){const w=2*Math.PI*f/fs,c=2*Math.cos(w);let s1=0,s2=0;
 for(let i=0;i<buf.length;i++){const s=buf[i]+c*s1-s2;s2=s1;s1=s;}
 return s1*s1+s2*s2-c*s1*s2;}
function analyse(buf,fs){let e=0;for(let i=0;i<buf.length;i++)e+=buf[i]*buf[i];
 const rms=Math.sqrt(e/buf.length),db=20*Math.log10(rms+1e-9);
 let best=-1,bp=0;
 if(e>0)for(let k=0;k<FREQ.length;k++){const p=goertzel(buf,FREQ[k],fs);if(p>bp){bp=p;best=k;}}
 const ratio=e>0?bp/(buf.length*e):0;
 return {db,tone:(db>-50&&ratio>0.25)?best:-1};}
function onAudio(buf,fs){
 const r=analyse(buf,fs);lvl.value=r.db;lv.textContent=r.db.toFixed(0)+' dBFS';
 const now=performance.now();
 if(now-lastRssi>100){lastRssi=now;
  send('/rssi?v='+(r.db>-55?Math.max(-120,Math.min(-40,Math.round(r.db-50))):'off'));}
 if(r.tone>=0){send('/tone?i='+r.tone);const c=SYM[r.tone];
  if(detHist.slice(-1)!=c)detHist=(detHist+c).slice(-12);det.textContent=detHist;lastTone=now;}
 else if(now-lastTone>1500&&detHist){detHist='';det.textContent='-';}}
function startGraph(node,out){actx=node.context;
 proc=actx.createScriptProcessor(1024,1,1);proc.onaudioprocess=e=>onAudio(e.inputBuffer.getChannelData(0),actx.sampleRate);
 node.connect(proc);const mute=actx.createGain();mute.gain.value=0;proc.connect(mute);mute.connect(actx.destination);
 if(out)node.connect(actx.destination);audioOn=true;ast.textContent='Stopp';}
async function stopAudio(){if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;
 if(srcNode&&srcNode.stop){try{srcNode.stop()}catch(e){}}
 if(proc)proc.disconnect();if(actx)await actx.close();actx=proc=srcNode=null;audioOn=false;ast.textContent='Start';send('/rssi?v=off');}
ast.onclick=async()=>{if(audioOn){await stopAudio();return;}
 stream=await navigator.mediaDevices.getUserMedia({audio:{deviceId:dev.value?{exact:dev.value}:undefined,echoCancellation:false,noiseSuppression:false,autoGainControl:false}});
 actx=new AudioContext();srcNode=actx.createMediaStreamSource(stream);startGraph(srcNode,false);};
wplay.onclick=async()=>{if(audioOn)await stopAudio();const f=wav.files[0];if(!f)return;
 actx=new AudioContext();const b=await actx.decodeAudioData(await f.arrayBuffer());
 srcNode=actx.createBufferSource();srcNode.buffer=b;startGraph(srcNode,true);srcNode.start();srcNode.onended=()=>setTimeout(stopAudio,500);};
const ctx=lcd.getContext('2d');const img=ctx.createImageData(128,64);
async function tick(){try{const s=await (await fetch('/state')).json();
 const on=s.on,px=s.px,d=img.data;
 for(let i=0;i<8192;i++){const v=on&&px[i]=='1';d[i*4]=v?10:155;d[i*4+1]=v?20:190;d[i*4+2]=v?40:70;d[i*4+3]=255;}
 ctx.putImageData(img,0,0);info.textContent='t='+(s.cycles/48e6).toFixed(2)+' s  speed x'+s.speed.toFixed(2);}catch(e){}
 setTimeout(tick,66);}
tick();
</script>"""


class Live:
    def __init__(self, radio, speed=1.0):
        self.r = radio
        self.lock = threading.Lock()
        self.speed = speed
        self.measured = 0.0
        self.running = True

    def loop(self):
        t0, c0 = time.monotonic(), self.r.m.cycles
        last = t0
        while self.running:
            with self.lock:
                self.r.run_ms(10)
            now = time.monotonic()
            virt = (self.r.m.cycles - c0) / 48e6
            wall = now - t0
            target = virt / self.speed
            if target > wall:
                time.sleep(target - wall)
            if now - last > 1:
                self.measured = virt / max(wall, 1e-9)
                last = now
                t0, c0 = now, self.r.m.cycles   # re-anchor so a slow boot is not "caught up"

    def state(self):
        with self.lock:
            rows = self.r.lcd.pixels()
            return {"on": self.r.lcd.on, "px": "".join("".join(map(str, row)) for row in rows),
                    "cycles": self.r.m.cycles, "speed": self.measured}

    def handler(self):
        live = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body, ctype="application/json"):
                b = body if isinstance(body, bytes) else body.encode()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path.startswith("/state"):
                    self._send(json.dumps(live.state()))
                else:
                    self._send(PAGE, "text/html; charset=utf-8")

            def do_POST(self):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                with live.lock:
                    r = live.r
                    if u.path == "/key":
                        (r.keypad.press if q["down"] == "1" else r.keypad.release)(q["name"])
                    elif u.path == "/rssi":
                        r.bk4819.rssi_override = None if q["v"] == "off" else int(q["v"])
                    elif u.path == "/tone":
                        r.bk4819.emit_5tone(int(q["i"]))
                    elif u.path == "/zvei":
                        live.pending_zvei = (q["code"], int(q.get("dbm", -60)))
                self._send("{}")
        return H


def serve(radio, port=8080, speed=1.0):
    live = Live(radio, speed)
    live.pending_zvei = None

    def loop():
        t0, c0, last = time.monotonic(), radio.m.cycles, time.monotonic()
        while live.running:
            z = live.pending_zvei
            with live.lock:
                if z:
                    live.pending_zvei = None
                    radio.send_zvei(z[0], dbm=z[1], tail_ms=100)
                else:
                    radio.run_ms(10)
            now = time.monotonic()
            virt = (radio.m.cycles - c0) / 48e6
            if virt / speed > now - t0:
                time.sleep(virt / speed - (now - t0))
            if now - last > 1:
                live.measured = virt / max(now - t0, 1e-9)
                t0, c0, last = now, radio.m.cycles, now

    threading.Thread(target=loop, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", port), live.handler())
    print(f"live view: http://localhost:{port}  (Strg+C beendet)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        live.running = False
