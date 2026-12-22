"""Live view: emulator thread + tiny HTTP server (stdlib only). Open http://localhost:8080"""
import collections
import json
import os
import queue
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

UART_TURBO = 8.0   # speed factor while a host is talking over the UART

PAGE = r"""<!doctype html><meta charset=utf-8><title>UV-K5 Emulator</title>
<style>
body{font:14px system-ui;background:#222;color:#ddd;margin:16px}
#wrap{display:flex;gap:24px;flex-wrap:wrap;align-items:flex-start}
#side{width:420px}
#main{width:528px}
#bar a{text-decoration:none}
fieldset{box-sizing:border-box;width:100%}
.pad{justify-content:center}
canvas{display:block}
canvas{border:8px solid #111;border-radius:6px;image-rendering:pixelated;background:#9bbe46;width:512px;height:256px}
.pad{display:grid;grid-template-columns:repeat(5,64px);grid-template-rows:repeat(4,40px);gap:6px}
#bar{display:flex;gap:8px;align-items:center;margin-bottom:14px;flex-wrap:wrap}
#bar button{height:40px;padding:0 16px;white-space:nowrap}
#bar a{display:flex}
#fwname{margin-left:8px;color:#9c9}
#fwname.err{color:#f66;white-space:pre-wrap;max-width:560px;font:12px monospace}
button{height:40px;border:0;border-radius:6px;background:#444;color:#eee;font-size:15px;cursor:pointer}
.pad button{height:auto}
button:active,button.on{background:#c60}
fieldset{border:1px solid #555;margin:0 0 12px;padding:8px}
#info{font:12px monospace;color:#999;margin-top:8px}
</style>
<div id=bar>
<button id=fwbtn data-t=fwload></button>
<button id=eebtn data-t=eeload></button>
<a id=eesave href="/eeprom.bin" download="eeprom.bin"><button data-t=eesave></button></a>
<button id=rst data-t=restart></button>
<button id=blbtn>Bootloader</button>
<button id=clrfw data-t=clrfw></button>
<button id=clrmem data-t=clrmem></button>
<button id=quit data-t=quit></button>
<button id=lang title="Sprache / language">DE</button>
<span id=fwname></span>
<input type=file id=fwfile hidden accept=".bin"><input type=file id=eefile hidden accept=".bin,.eeprom,.dat">
</div>
<div id=wrap>
<div id=main><canvas id=lcd width=128 height=64></canvas><div id=info></div>
<fieldset style="margin-top:12px"><legend data-t=keys></legend>
<div class=pad id=pad></div></fieldset>
</div>
<div id=side>
<fieldset><legend data-t=rx></legend>
RSSI <input id=rssi type=range min=-130 max=-40 value=-120 style="width:200px"> <span id=rv data-t=noise></span><br><br>
<span data-t=fivetone></span> <input id=code value=12345 size=14 pattern="[0-9RrPp]+" title="0-9, R, P = pause"> <input id=dbm value=-60 size=4> dBm <button id=zsend style="width:80px" data-t=send></button><br><br>
<span data-t=zfn></span> <select id=zfn><option value="" data-t=fnnone></option><option value=feuer data-t=fnfire></option><option value=probe data-t=fntest></option><option value=zivilalarm data-t=fnalarm></option><option value=warnung data-t=fnwarn></option><option value=entwarnung data-t=fnclear></option></select>
</fieldset>
<fieldset><legend data-t=spk></legend>
<label><input type=checkbox id=spk> <span data-t=spkon></span></label> <select id=outdev style="width:200px"><option value="" data-t=defout></option></select><br><br>
<span data-t=volume></span> <input id=vol type=range min=0 max=100 value=60 style="width:160px"> <span id=spkinfo>-</span>
</fieldset>
<fieldset><legend data-t=ain></legend>
<select id=dev style="width:260px"><option value="" data-t=pickin></option></select>
<button id=ast style="width:80px" data-t=start></button><br><br>
<input type=file id=wav accept="audio/*"> <button id=wplay style="width:80px" data-t=play></button><br><br>
<span data-t=level></span> <meter id=lvl min=-80 max=0 value=-80 style="width:180px"></meter> <span id=lv></span><br>
<span data-t=detected></span> <b id=det style="font-size:18px">-</b>
</fieldset></div></div>
<script>
const I18N={
en:{fwload:'Load firmware …',eeload:'Load EEPROM …',eesave:'Save EEPROM',restart:'Restart',clrfw:'Clear firmware',clrmem:'Clear EEPROM',quit:'Quit emulator',
 keys:'Keys (PC keyboard too: Enter=MENU, Esc=EXIT, Space=PTT)',rx:'Receive',noise:'noise',fivetone:'5-tone',send:'send',
 zfn:'Double tone after it',fnnone:'none',fnfire:'Fire alarm',fntest:'Test alarm',fnalarm:'Civil protection: alarm',fnwarn:'Civil protection: warning',fnclear:'Civil protection: all clear',
 spk:'Speaker (audio output)',spkon:'Sound on',defout:'Default output',volume:'Volume',
 ain:'Audio input (5-tone decoder in the browser)',pickin:'(choose input)',start:'Start',stop:'Stop',play:'Play',level:'Level',detected:'Detected:',
 nomic:'Microphone access denied',nofw:'no firmware',emuerr:'Emulator error:\n',
 bl:'BOOTLOADER MODE: does not answer CHIRP. "Restart" starts the firmware again.',
 qclrfw:'Remove the firmware? (The EEPROM content is kept.)',qclrmem:'Erase the EEPROM (all 0xFF) and restart?',
 qquit:'Quit the emulator? The EEPROM is saved.',bye:'Emulator stopped. You can close this tab.',err:'Error'},
de:{fwload:'Firmware laden …',eeload:'EEPROM laden …',eesave:'EEPROM speichern',restart:'Neustart',clrfw:'Firmware löschen',clrmem:'Speicher löschen',quit:'Emulator beenden',
 keys:'Tasten (auch PC-Tastatur: Enter=MENU, Esc=EXIT, Leertaste=PTT)',rx:'Empfang',noise:'Rauschen',fivetone:'5-Ton',send:'senden',
 zfn:'Doppelton danach',fnnone:'keiner',fnfire:'Feueralarm',fntest:'Probealarm',fnalarm:'Zivilschutzalarm',fnwarn:'Zivilschutzwarnung',fnclear:'Zivilschutzentwarnung',
 spk:'Lautsprecher (Audio-Ausgang)',spkon:'Ton an',defout:'Standard-Ausgang',volume:'Lautstärke',
 ain:'Audio-Eingang (5-Ton-Decoder im Browser)',pickin:'(Eingang wählen)',start:'Start',stop:'Stopp',play:'Abspielen',level:'Pegel',detected:'Erkannt:',
 nomic:'Mikrofon-Zugriff verweigert',nofw:'keine Firmware',emuerr:'Emulator-Fehler:\n',
 bl:'BOOTLOADER-MODUS: antwortet nicht auf CHIRP. "Neustart" startet die Firmware wieder.',
 qclrfw:'Firmware entfernen? (Der EEPROM-Inhalt bleibt.)',qclrmem:'EEPROM löschen (alles 0xFF) und neu starten?',
 qquit:'Emulator beenden? Der EEPROM wird gespeichert.',bye:'Emulator beendet. Der Tab kann geschlossen werden.',err:'Fehler'}};
let LANG=localStorage.getItem('lang')||'en';
function T(k){return (I18N[LANG]||I18N.en)[k]||I18N.en[k]||k;}
function applyLang(){document.documentElement.lang=LANG;
 for(const e of document.querySelectorAll('[data-t]'))e.textContent=T(e.dataset.t);
 lang.textContent=LANG=='en'?'DE':'EN';}
const keys=[["PTT","PTT",1,1,1,2],["SIDE1","S1",1,3,1,1],["SIDE2","S2",1,4,1,1],
["1","1",2,1],["2","2",3,1],["3","3",4,1],["4","4",2,2],["5","5",3,2],["6","6",4,2],["7","7",2,3],["8","8",3,3],["9","9",4,3],
["STAR","*",2,4],["0","0",3,4],["F","#",4,4],
["MENU","MENU",5,1],["UP","▲",5,2],["DOWN","▼",5,3],["EXIT","EXIT",5,4]];
const pad=document.getElementById('pad');
function send(path){fetch(path,{method:'POST'});}
for(const [k,l,c,r,cs,rs] of keys){const b=document.createElement('button');b.textContent=l;b.id='k'+k;b.style.gridColumn=c+(cs?' / span '+cs:'');b.style.gridRow=r+(rs?' / span '+rs:'');
 const dn=()=>send('/key?name='+k+'&down=1'),up=()=>send('/key?name='+k+'&down=0');
 b.onmousedown=dn;b.onmouseup=up;b.onmouseleave=e=>{if(e.buttons)up()};b.ontouchstart=e=>{e.preventDefault();dn()};b.ontouchend=up;pad.append(b);}
const map={Enter:"MENU",ArrowUp:"UP",ArrowDown:"DOWN",Escape:"EXIT","*":"STAR","#":"F"," ":"PTT"};
for(let d=0;d<10;d++)map[""+d]=""+d;
const held=new Set();
addEventListener('keydown',e=>{if(e.target.tagName=='INPUT')return;const k=map[e.key];if(!k||held.has(k))return;held.add(k);send('/key?name='+k+'&down=1');e.preventDefault();});
addEventListener('keyup',e=>{const k=map[e.key];if(!k||!held.has(k))return;held.delete(k);send('/key?name='+k+'&down=0');});
rssi.oninput=()=>{rv.textContent=rssi.value+' dBm';send('/rssi?v='+rssi.value);};
rv.onclick=()=>{rv.textContent=T('noise');send('/rssi?v=off');};
code.oninput=()=>{code.value=code.value.toUpperCase().replace(/[^0-9RP]/g,'');};
zsend.onclick=()=>send('/zvei?code='+encodeURIComponent(code.value)+'&dbm='+dbm.value+'&fn='+zfn.value);

// ---- Audio input: ZVEI-1 tone decoder (Goertzel), feeds the emulated BK4819 ----
const FREQ=[1060,1160,1270,1400,1530,1670,1830,2000,2200,2400,2600];
const SYM="1234567890R";
let actx=null,srcNode=null,stream=null,proc=null,lastRssi=0,lastTone=0,audioOn=false,detHist="";
async function listDevices(){
 try{const t=await navigator.mediaDevices.getUserMedia({audio:true});t.getTracks().forEach(x=>x.stop());}catch(e){det.textContent=T('nomic');}
 const ds=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind=='audioinput');
 dev.innerHTML='';for(const d of ds){const o=document.createElement('option');o.value=d.deviceId;o.textContent=d.label||d.deviceId;dev.append(o);}
 const os=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind=='audiooutput'&&d.deviceId!='default');
 for(const d of os){const o=document.createElement('option');o.value=d.deviceId;o.textContent=d.label||d.deviceId;outdev.append(o);}
}
// speaker: the emulator reports the AF output every 10 ms ([Hz, level] or 0), played with a small delay
let sctx=null,osc=null,osc2=null,sg=null,sg2=null,sEnd=0;
async function spkSink(){if(sctx&&sctx.setSinkId)try{await sctx.setSinkId(outdev.value||'');}catch(e){}}
spk.onchange=async()=>{if(spk.checked){sctx=new AudioContext();osc=sctx.createOscillator();sg=sctx.createGain();sg.gain.value=0;
 osc.connect(sg);sg.connect(sctx.destination);osc.start();
 osc2=sctx.createOscillator();sg2=sctx.createGain();sg2.gain.value=0;osc2.connect(sg2);sg2.connect(sctx.destination);osc2.start();sEnd=0;await spkSink();}
 else if(sctx){await sctx.close();sctx=osc=osc2=sg=sg2=null;spkinfo.textContent='-';}};
outdev.onchange=spkSink;
function spkFeed(aud){if(!sctx)return;const now=sctx.currentTime;
 if(!aud||!aud.length){if(sEnd<now){sg.gain.setTargetAtTime(0,now,0.003);sg2.gain.setTargetAtTime(0,now,0.003);spkinfo.textContent='-';}return;}
 if(sEnd<now+0.05||sEnd>now+0.4)sEnd=now+0.12;   // start, underrun or backlog: re-anchor the jitter buffer
 const v=vol.value/100*0.5;
 for(const a of aud){if(a){const f=[].concat(a[0]),g=a[1]*v/f.length;osc.frequency.setValueAtTime(f[0],sEnd);sg.gain.setTargetAtTime(g,sEnd,0.003);
  if(f[1])osc2.frequency.setValueAtTime(f[1],sEnd);sg2.gain.setTargetAtTime(f[1]?g:0,sEnd,0.003);}
  else{sg.gain.setTargetAtTime(0,sEnd,0.003);sg2.gain.setTargetAtTime(0,sEnd,0.003);}sEnd+=0.01;}
 const l=aud[aud.length-1];spkinfo.textContent=l?[].concat(l[0]).join(' + ')+' Hz':'-';}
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
 if(out)node.connect(actx.destination);audioOn=true;ast.textContent=T('stop');}
async function stopAudio(){if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;
 if(srcNode&&srcNode.stop){try{srcNode.stop()}catch(e){}}
 if(proc)proc.disconnect();if(actx)await actx.close();actx=proc=srcNode=null;audioOn=false;ast.textContent=T('start');send('/rssi?v=off');}
ast.onclick=async()=>{if(audioOn){await stopAudio();return;}
 stream=await navigator.mediaDevices.getUserMedia({audio:{deviceId:dev.value?{exact:dev.value}:undefined,echoCancellation:false,noiseSuppression:false,autoGainControl:false}});
 actx=new AudioContext();srcNode=actx.createMediaStreamSource(stream);startGraph(srcNode,false);};
wplay.onclick=async()=>{if(audioOn)await stopAudio();const f=wav.files[0];if(!f)return;
 actx=new AudioContext();const b=await actx.decodeAudioData(await f.arrayBuffer());
 srcNode=actx.createBufferSource();srcNode.buffer=b;startGraph(srcNode,true);srcNode.start();srcNode.onended=()=>setTimeout(stopAudio,500);};
async function upload(path,file,label){const r=await fetch(path,{method:'POST',body:await file.arrayBuffer()});
 const j=await r.json();if(!j.ok)alert(j.error||T('err'));else if(label)fwname.textContent=label;}
fwbtn.onclick=()=>fwfile.click();eebtn.onclick=()=>eefile.click();
fwfile.onchange=()=>{const f=fwfile.files[0];if(f)upload('/firmware?name='+encodeURIComponent(f.name),f,f.name);fwfile.value='';};
eefile.onchange=()=>{const f=eefile.files[0];if(f)upload('/eeprom',f);eefile.value='';};
rst.onclick=()=>send('/reset');blbtn.onclick=()=>send('/bootloader');
clrfw.onclick=()=>{if(confirm(T('qclrfw')))send('/clear-firmware');};
clrmem.onclick=()=>{if(confirm(T('qclrmem')))send('/clear-memory');};
lang.onclick=()=>{LANG=LANG=='en'?'de':'en';localStorage.setItem('lang',LANG);applyLang();};
let stopped=false;
quit.onclick=async()=>{if(!confirm(T('qquit')))return;stopped=true;try{await fetch('/quit',{method:'POST'});}catch(e){}
 if(sctx)sctx.close();document.body.innerHTML='<p style="font-size:18px;margin:40px">'+T('bye')+'</p>';};
applyLang();
const ctx=lcd.getContext('2d');const img=ctx.createImageData(128,64);
async function tick(){try{const s=await (await fetch('/state')).json();
 const on=s.on,px=s.px,d=img.data;
 for(let i=0;i<8192;i++){const v=on&&px[i]=='1';d[i*4]=v?10:155;d[i*4+1]=v?20:190;d[i*4+2]=v?40:70;d[i*4+3]=255;}
 ctx.putImageData(img,0,0);spkFeed(s.aud);if(s.error){fwname.className='err';fwname.textContent=T('emuerr')+s.error;}else{if(s.bl){fwname.className='err';fwname.textContent=T('bl');}else{fwname.className='';fwname.textContent=s.fw||T('nofw');}}info.textContent='t='+(s.cycles/48e6).toFixed(2)+' s  speed x'+s.speed.toFixed(2)+(s.uart?'  |  '+s.uart:'');}catch(e){}
 if(!stopped)setTimeout(tick,66);}
tick();
</script>"""


class Store:
    """Remembers the last firmware and EEPROM between runs (files next to the start script)."""
    def __init__(self, folder=None):
        self.dir = folder or os.environ.get("UVK5_DATA") or "uv-k5-emulator-data"
        if not folder and not os.environ.get("UVK5_DATA") and not os.path.isdir(self.dir) \
                and os.path.isdir("uv-k5-sim-data"):
            try:        # data folder of the time before the rename (uv-k5-sim)
                os.rename("uv-k5-sim-data", self.dir)
            except OSError:
                self.dir = "uv-k5-sim-data"

    def _w(self, name, data):
        try:
            os.makedirs(self.dir, exist_ok=True)
            with open(os.path.join(self.dir, name), "wb") as f:
                f.write(data)
        except OSError:
            pass

    def _r(self, name):
        try:
            with open(os.path.join(self.dir, name), "rb") as f:
                return f.read()
        except OSError:
            return None

    def save_fw(self, fw, name):
        self._w("last-firmware.bin", fw)
        self._w("last-firmware.name", name.encode())

    def clear_fw(self):
        for n in ("last-firmware.bin", "last-firmware.name"):
            try:
                os.remove(os.path.join(self.dir, n))
            except OSError:
                pass

    def save_eeprom(self, data):
        self._w("last-eeprom.bin", bytes(data))

    def load(self):
        fw, name, ee = self._r("last-firmware.bin"), self._r("last-firmware.name"), self._r("last-eeprom.bin")
        return fw, (name or b"").decode(errors="replace"), (ee if ee and len(ee) == 0x2000 else None)


class Live:
    def __init__(self, radio=None, speed=1.0, fw_name=""):
        self.r = radio
        self.fw = None            # raw image currently running
        self.fw_name = fw_name
        self.eeprom = None        # bytes: image to boot with (updated when downloading/resetting)
        self.lock = threading.Lock()
        self.speed = speed
        self.measured = 0.0
        self.running = True
        self.pending_zvei = None
        self.zvei = None        # running 5-tone transmission (Radio.zvei_steps)
        self.zvei_left = 0      # milliseconds until its next change
        self.error = ""
        self.store = Store()
        self.bridge = None
        self.bl = None            # Bootloader instance while in bootloader mode
        self.saved = 0.0
        self.cmds = queue.Queue()   # all Unicorn work runs on the emulator thread only

    def call(self, fn, timeout=30):
        """Run fn on the emulator thread, wait for it, re-raise its exception."""
        done = threading.Event()
        box = {}
        self.cmds.put((fn, done, box))
        if not done.wait(timeout):
            raise TimeoutError("emulator thread did not respond")
        if "exc" in box:
            raise box["exc"]
        return box.get("val")

    def _drain(self):
        while True:
            try:
                fn, done, box = self.cmds.get_nowait()
            except queue.Empty:
                return
            try:
                box["val"] = fn()
            except Exception as e:
                box["exc"] = e
            done.set()

    # -- firmware / eeprom management (call with lock held) ------------
    def boot(self, fw=None, eeprom=None, name=None):
        from .system import Radio
        if fw is not None:
            self.fw = fw
        if name is not None:
            self.fw_name = name
        if eeprom is not None:
            self.eeprom = eeprom
        elif self.r is not None:
            self.eeprom = bytes(self.r.eeprom.mem)
        self._set_radio(Radio(self.fw, self.eeprom))
        self.r.audio_log = collections.deque(maxlen=50)
        self.bl = None
        self.error = ""
        if self.fw is not None:
            self.store.save_fw(self.fw, self.fw_name)
        if self.eeprom is not None:
            self.store.save_eeprom(self.eeprom)

    def save_now(self):
        """Write the EEPROM to the data folder (before quitting)."""
        if self.r is not None:
            self.store.save_eeprom(bytes(self.r.eeprom.mem))

    def _set_radio(self, r):
        old, self.r = self.r, r
        if old is not None and old is not r:
            old.m.close()

    def uart_status(self):
        b = self.bridge
        return b.status() if b else ""

    def uart(self):
        """UART-like object (tx/rx deques) of the running radio, or of the bootloader."""
        if self.r is not None:
            return self.r.uart
        return self.bl

    def clear_firmware(self):
        """Remove the firmware: the radio is 'empty' (no program), EEPROM is kept."""
        if self.r is not None:
            self.eeprom = bytes(self.r.eeprom.mem)
            self.store.save_eeprom(self.eeprom)
        self._set_radio(None)
        self.bl = None
        self.fw = None
        self.fw_name = ""
        self.error = ""
        self.store.clear_fw()

    def clear_memory(self):
        """Erase the EEPROM (all 0xFF) and restart the firmware, if any."""
        self.eeprom = b"\xff" * 0x2000
        self.store.save_eeprom(self.eeprom)
        if self.fw is not None and self.bl is None:
            self.boot(eeprom=self.eeprom)

    def enter_bootloader(self):
        from .bootloader import Bootloader
        if self.r is not None:
            self.eeprom = bytes(self.r.eeprom.mem)
            self.store.save_eeprom(self.eeprom)
        self._set_radio(None)
        self.error = ""

        def done(image):
            self.cmds.put((lambda: self._flashed(image), threading.Event(), {}))
        self.bl = Bootloader(done)

    def _flashed(self, image):
        self.bl = None
        self.boot(fw=image, name="flashed via bootloader")

    def loop(self, speed):
        while self.running:
            try:
                self._loop(speed)
            except Exception:
                import traceback
                self.error = traceback.format_exc()
                print(self.error)
                try:
                    with open("uv-k5-emulator-error.log", "a") as f:
                        f.write(self.error + "\n")
                except OSError:
                    pass
                # keep serving; a new firmware / reset clears the error
                while self.running and self.error:
                    time.sleep(0.2)

    def _loop(self, speed):
        t0, c0, last = time.monotonic(), 0, time.monotonic()
        r0 = None
        eff0 = speed
        while self.running:
            with self.lock:
                self._drain()
                r = self.r
                if r is not r0:
                    r0, t0, c0 = r, time.monotonic(), (r.m.cycles if r else 0)
                    self.zvei = None
                if r is None:
                    if self.bl:
                        self.bl.poll()
                else:
                    step = 10
                    if self.pending_zvei:
                        z, self.pending_zvei = self.pending_zvei, None
                        if self.zvei:
                            self.zvei.close()       # restores the RSSI setting
                        self.zvei, self.zvei_left = r.zvei_steps(z[0], dbm=z[1], function=z[2], tail_ms=100), 0
                    if self.zvei:
                        if self.zvei_left <= 0:
                            self.zvei_left = next(self.zvei, 0)
                        if self.zvei_left > 0:
                            step = min(10, self.zvei_left)
                            self.zvei_left -= step
                        else:
                            self.zvei = None
                    r.run_ms(step)
                    u = r.uart
                    if r.m.reset_requested or (u.reset_at and time.monotonic() >= u.reset_at and not u.rx):
                        self.boot()         # restart like the radio; EEPROM (e.g. a CHIRP upload) is kept
                        continue
                cyc = r.m.cycles if r else 0
                # Autosave only while no host talks over the UART (a slow disk, virus scanner or sync
                # client must never delay a CHIRP reply) and write from a helper thread.
                if (r is not None and r.eeprom.dirty and time.monotonic() - self.saved > 2
                        and time.monotonic() - r.uart.last_host > 3):
                    snapshot = bytes(r.eeprom.mem)
                    r.eeprom.dirty = False
                    self.saved = time.monotonic()
                    threading.Thread(target=self.store.save_eeprom, args=(snapshot,), daemon=True).start()
            now = time.monotonic()
            if r is None:
                time.sleep(0.02)
                continue
            # While the host talks over the UART (CHIRP has a 0.5 s reply timeout, the firmware needs
            # ~300 virtual ms per EEPROM block) run faster than real time so replies arrive in time.
            busy = bool(r.uart.rx) or now - r.uart.last_host < 1.0
            eff = speed * (UART_TURBO if busy else 1.0)
            if eff != eff0:
                eff0, t0, c0 = eff, now, cyc
            virt = (cyc - c0) / 48e6
            if virt / eff > now - t0:
                time.sleep(virt / eff - (now - t0))
            if now - last > 1:
                self.measured = virt / max(now - t0, 1e-9)
                t0, c0, last = now, cyc, now

    def state(self):
        with self.lock:
            r = self.r
            if r is None:
                return {"on": False, "px": "0" * 8192, "cycles": 0, "speed": 0, "fw": "bootloader mode (waiting for a flash tool)" if self.bl else "", "error": self.error, "uart": self.uart_status(),
                        "bl": self.bl is not None}
            rows = r.lcd.pixels()
            return {"on": r.lcd.on, "px": "".join("".join(map(str, row)) for row in rows),
                    "cycles": r.m.cycles, "speed": self.measured, "fw": self.fw_name,
                    "error": self.error, "uart": self.uart_status(), "bl": False, "aud": self._audio()}

    def _audio(self):
        """Speaker output since the last poll, one entry per 10 ms: [Hz, level] or 0 (silent)."""
        q = self.r.audio_log if self.r is not None else None
        out = []
        while q:
            a = q.popleft()
            out.append([a[0], round(a[1], 3)] if a else 0)
        return out

    def handler(self):
        live = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body, ctype="application/json", extra=None):
                b = body if isinstance(body, bytes) else body.encode()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(b)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path.startswith("/state"):
                    self._send(json.dumps(live.state()))
                elif self.path.startswith("/eeprom.bin"):
                    with live.lock:
                        data = bytes(live.r.eeprom.mem) if live.r else (live.eeprom or b"\xff" * 0x2000)
                    self._send(data, "application/octet-stream")
                else:
                    self._send(PAGE, "text/html; charset=utf-8")

            def do_POST(self):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                out = {"ok": True}
                try:
                    if u.path == "/firmware":
                        from .firmware import load_firmware
                        fw = load_firmware(body)
                        live.call(lambda: live.boot(fw=fw, name=q.get("name", "Firmware")))
                    elif u.path == "/eeprom":
                        if len(body) != 0x2000:
                            raise ValueError(f"EEPROM image must be 8192 bytes (got {len(body)})")
                        live.eeprom = bytes(body)
                        if live.fw:
                            live.call(lambda: live.boot(eeprom=live.eeprom))
                    elif u.path == "/clear-firmware":
                        live.call(live.clear_firmware)
                    elif u.path == "/clear-memory":
                        live.call(live.clear_memory)
                    elif u.path == "/bootloader":
                        live.call(live.enter_bootloader)
                    elif u.path == "/quit":
                        live.call(live.save_now)
                        threading.Timer(0.3, live.srv.shutdown).start()
                    elif u.path == "/reset":
                        if live.fw:
                            live.call(live.boot)
                        else:
                            live.call(lambda: setattr(live, "bl", None))   # leave bootloader mode without firmware
                    else:
                        with live.lock:
                            r = live.r
                            if r is None:
                                pass
                            elif u.path == "/key":
                                (r.keypad.press if q["down"] == "1" else r.keypad.release)(q["name"])
                            elif u.path == "/rssi":
                                r.bk4819.rssi_override = None if q["v"] == "off" else int(q["v"])
                            elif u.path == "/tone":
                                r.bk4819.emit_5tone(int(q["i"]))
                            elif u.path == "/zvei":
                                fn = q.get("fn") or None
                                if set(q["code"].upper()) - set(r.ZVEI_INDEX) - {"P"}:
                                    raise ValueError("5-tone: only 0-9, R and P allowed")
                                if fn and fn not in r.ZVEI_FUNCTIONS:
                                    raise ValueError("unknown ZVEI function")
                                live.pending_zvei = (q["code"], int(q.get("dbm", -60)), fn)
                except Exception as e:      # bad file etc.: report to the page
                    out = {"ok": False, "error": str(e)}
                self._send(json.dumps(out))
        return H


def serve(radio=None, port=8080, speed=1.0, fw=None, fw_name="", open_browser=False, eeprom=None,
          serial_port=None, uart_tcp=None, bootloader=False, uart_log=False):
    sys.setswitchinterval(0.001)    # let the UART bridge threads run promptly
    live = Live(None, speed, fw_name)
    if not fw:                  # nothing given on the command line: continue with the last session
        sfw, sname, see = live.store.load()
        if sfw:
            fw, fw_name = sfw, sname or "last firmware"
            live.fw_name = fw_name
            eeprom = eeprom or see
    live.fw = fw
    live.eeprom = eeprom
    if bootloader:
        live.fw = fw
        live.cmds.put((live.enter_bootloader, threading.Event(), {}))
    elif fw:
        live.cmds.put((live.boot, threading.Event(), {}))   # first boot happens on the emulator thread
    # Unicorn needs a deep native stack; the default thread stack is too small on Windows.
    old = threading.stack_size()
    threading.stack_size(64 * 1024 * 1024)
    try:
        threading.Thread(target=live.loop, args=(speed,), daemon=True).start()
    finally:
        threading.stack_size(old)
    try:
        srv = live.srv = ThreadingHTTPServer(("127.0.0.1", port), live.handler())
    except OSError as e:
        print(f"port {port} not available: {e}")
        return
    if serial_port or uart_tcp:
        from .bridge import Bridge
        live.bridge = Bridge(live.uart, serial_port, uart_tcp, verbose=uart_log)
    url = f"http://localhost:{port}"
    print(f"live view: {url}  (Ctrl+C or 'Quit emulator' stops it)")
    if open_browser:
        import webbrowser
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    live.running = False
    print("emulator stopped")
