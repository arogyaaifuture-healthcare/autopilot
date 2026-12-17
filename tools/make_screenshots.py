"""Renders static copies of the app screens (real globals.css + same markup) to PNG with Playwright.
Sample data only. Run: python3 tools/make_screenshots.py out_dir"""
import math, sys, pathlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
CSS = (ROOT / "web/app/globals.css").read_text()
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "screens"); OUT.mkdir(parents=True, exist_ok=True)

HERO_JS = """
<script>
(function(){const c=document.getElementById('hero');if(!c)return;const dpr=2;const W=c.clientWidth,H=c.clientHeight;c.width=W*dpr;c.height=H*dpr;
const g=c.getContext('2d');g.scale(dpr,dpr);const f=H/(2*Math.tan(22.5*Math.PI/180));
function rot(p,ry,rx){let[x,y,z]=p;let cs=Math.cos(ry),sn=Math.sin(ry);[x,z]=[x*cs+z*sn,-x*sn+z*cs];cs=Math.cos(rx);sn=Math.sin(rx);[y,z]=[y*cs-z*sn,y*sn+z*cs];return[x,y,z]}
function pr(p){const dz=9-p[2];return[W/2+p[0]/dz*f,H/2-(p[1]-0.6)/dz*f,dz]}
const RY=0.95,RX=0.28;const T=${T};
// dust
let seed=7;const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647;
const dust=[];for(let i=0;i<900;i++){const r=2+rnd()*5,t=rnd()*6.283,y=(rnd()-.5)*5;dust.push([Math.cos(t)*r,y,Math.sin(t)*r])}
for(const d of dust){const p=pr(rot(d,RY*0.3,0));g.fillStyle='rgba(255,255,255,.45)';g.fillRect(p[0],p[1],1.2,1.2)}
// glow
const gc=pr([0,0,0]);const gr=g.createRadialGradient(gc[0],gc[1],2,gc[0],gc[1],70);gr.addColorStop(0,'rgba(124,92,255,.95)');gr.addColorStop(.5,'rgba(255,61,113,.35)');gr.addColorStop(1,'rgba(124,92,255,0)');g.fillStyle=gr;g.beginPath();g.arc(gc[0],gc[1],70,0,7);g.fill();
// frames
const quads=[];for(let i=0;i<14;i++){const a=i/14*Math.PI*2;const pos=[Math.cos(a)*3.4,Math.sin(a*2)*0.35,Math.sin(a)*3.4];const yaw=-a+Math.PI/2;
 const corners=[[-.75,.46,0],[.75,.46,0],[.75,-.46,0],[-.75,-.46,0]].map(q=>{let r=rot([q[0],q[1],q[2]],0,0);const cs=Math.cos(yaw),sn=Math.sin(yaw);let x=r[0]*cs+r[2]*sn,z=-r[0]*sn+r[2]*cs;return rot([x+pos[0],r[1]+pos[1],z+pos[2]],RY,RX)});
 const cz=corners.reduce((s,c)=>s+c[2],0)/4;quads.push({corners,cz,i})}
quads.sort((a,b)=>a.cz-b.cz);
for(const q of quads){const P=q.corners.map(pr);g.beginPath();P.forEach((p,k)=>k?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();
 g.fillStyle=q.i%2?'rgba(124,92,255,.22)':'rgba(255,61,113,.22)';g.fill();g.strokeStyle='rgba(255,255,255,.75)';g.lineWidth=1.1;g.stroke()}
// core icosahedron wireframe
const t=(1+Math.sqrt(5))/2;const V=[[-1,t,0],[1,t,0],[-1,-t,0],[1,-t,0],[0,-1,t],[0,1,t],[0,-1,-t],[0,1,-t],[t,0,-1],[t,0,1],[-t,0,-1],[-t,0,1]].map(v=>{const l=Math.hypot(...v)/1.15;return v.map(x=>x/l)});
const E=new Set();const F=[[0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],[1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],[3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],[4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]];
F.forEach(f=>[[f[0],f[1]],[f[1],f[2]],[f[2],f[0]]].forEach(e=>E.add(e.sort().join())));
g.strokeStyle='rgba(255,61,113,.9)';g.lineWidth=1.3;
E.forEach(k=>{const [a,b]=k.split(',').map(Number);const A=pr(rot(rot(V[a],0.9,0.5),RY,RX)),B=pr(rot(rot(V[b],0.9,0.5),RY,RX));g.beginPath();g.moveTo(A[0],A[1]);g.lineTo(B[0],B[1]);g.stroke()});
})();
</script>"""

def page(body, w, h, mobile=False):
    css = CSS + "\n*{animation:none!important}.rise{opacity:1!important;transform:none!important}.tilt:hover{transform:none}"
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><style>{css}
.hero3d canvas{{width:100%;height:100%;display:block}}</style></head><body><div class=aurora></div><div class=grain></div><main>{body}</main>{HERO_JS.replace('${T}','0')}</body></html>"""

STEPS = "".join(f'<span class="pill rise">{i+1} · {s}</span>' for i, s in enumerate(["Analyze channel","Find trends","Script","Voice & video","Publish"]))
LOGIN = f"""<div class=shell><section><div class=brand><span class=logo></span>CreatorFlow</div><h1>Your channel, <em>on autopilot.</em></h1>
<div class=hero3d><canvas id=hero></canvas></div>
<p class=sub>We study what your audience loves, find what's trending, write the script in your language, and make the video. You approve every step.</p><div class=steps>{STEPS}</div></section>
<section class="card tilt"><h2>Start creating</h2><p class=hint>Free credits included. No card needed.</p>
<div class=stack><a class="btn primary">▶ Continue with YouTube</a><a class=btn>◎ Continue with Instagram</a></div><div class=or>or use email</div>
<div class=tabs><button aria-selected=true>Create account</button><button aria-selected=false>Sign in</button></div>
<div class=stack><label>Name<input placeholder="Your name"></label><label>Email<input placeholder="you@example.com"></label><label>Password<input type=password placeholder="At least 8 characters"></label>
<button class="btn primary">Create account</button></div>
<p class=trust>🔒 We only read your channel to learn your style. We never post anything without your approval. Instagram needs a Business or Creator account.</p></section></div>"""

HEAD = lambda right: f'<div class=row><div class=brand><span class=logo></span>CreatorFlow Studio</div>{right}</div>'
RIGHT = '<div class=row><div class=credit><b>20</b> credits</div><a class="btn mini" style="width:auto">Buy credits</a><a class="btn mini" style="width:auto">Account</a><button class="btn mini" style="width:auto">Sign out</button></div>'
STEPPER = lambda i: '<div class=stepper>' + ''.join(f'<button {"aria-current=step" if k==i else ""}>{n}</button>' for k, n in enumerate(["1 · Channel","2 · Topics","3 · Script","4 · Video"])) + '</div>'
SAMPLE = '<p class=trust style="margin:0">Sample data for illustration</p>'

CHANNEL = f"""<div class=dash>{HEAD(RIGHT)}{STEPPER(0)}<section class=card><h2>Your channel</h2><div class=stack>
<div class=row><div><b>Desi Tech Talks</b><div class=credit>48,200 subscribers · 100 videos analysed</div></div><button class="btn mini" style="width:auto">Refresh</button></div>
<p class=sub style="font-size:15px"><b>Consumer tech explainers in Hindi.</b> Fast-paced, practical comparisons with a friendly, conversational tone and strong thumbnails.</p>
<div class=steps><span class=pill>1.8/week</span><span class=pill>median 21,400 views</span><span class=pill>9.5 min typical</span></div>
<div><div class=credit>Audience (last 90 days)</div><div class=bar>{''.join(f'<span style="height:{h}%"></span>' for h in [18,52,86,64,38,22,12,9,20,41,30,15])}</div></div>
<div><div class=credit>What works</div><ul><li>Phone comparison videos get 2.3× the median views per day</li><li>Titles with a clear price or year perform best</li><li>Videos of 8–12 minutes hold attention longest</li></ul></div>
<button class="btn primary">Find topics →</button></div></section>{SAMPLE}</div>"""

def topic(t, a, why, score, mins, approved=False):
    return f"""<article class=topic data-s={"approved" if approved else "proposed"}><span class=score>{score}/100 potential · {mins} min</span><h3>{t}</h3><p>{a}</p><p><b>Why now:</b> {why}</p>
<div class=row><button class="btn mini" style="width:auto">Skip</button><button class="btn primary mini" style="width:auto">{"✓ Approved" if approved else "Approve"}</button></div></article>"""
TOPICS = f"""<div class=dash>{HEAD(RIGHT)}{STEPPER(1)}<section class=card><div class=row><div><h2>Topic ideas</h2><p class=hint>Based on your channel and what's trending in your audience's region. Virality can't be guaranteed.</p></div><button class="btn primary mini" style="width:auto">More ideas · 2 credits</button></div>
<div class=grid2>{topic("Best phones under ₹20,000 in 2027: honest ranking","A data-led ranking using your comparison format.","Budget-phone launches dominate India's trending list this week.",82,10,True)}
{topic("Why your phone gets slow after 1 year (and 5 real fixes)","Myth-busting with simple tests anyone can repeat.","Related how-to videos are trending in your category.",74,8)}
{topic("5 free AI tools every student should use","Hands-on demos, no hype.","AI-tools videos show strong growth among your 18–24 audience.",69,7)}</div>
<button class="btn primary" style="margin-top:16px">Write script →</button></section>{SAMPLE}</div>"""

VIDEO = f"""<div class=dash>{HEAD(RIGHT)}{STEPPER(3)}<section class=card><h2>Create the video</h2><p class=hint>Voice, footage and captions are generated from your approved script.</p><div class=stack>
<label>Script<select><option>Best phones under ₹20,000 in 2027 · 10 min</option></select></label>
<div class=seg style="grid-template-columns:1fr 1fr"><button aria-pressed=true>▭ YouTube 16:9</button><button aria-pressed=false>▯ Shorts / Reels 9:16</button></div>
<div class=seg style="grid-template-columns:1fr 1fr"><button aria-pressed=true>1080p</button><button aria-pressed=false>720p</button></div>
<label>Voice<select><option>Aarav · Hindi · warm narrator</option></select></label>
<div><div class=line><div><b>Voice</b> · ElevenLabs (Eleven v3)</div><span class="chip paid">PAID · 30</span></div><div class=line><div><b>Visuals</b> · Free stock footage, then AI if needed<small>AI fallback only if you allow it</small></div><span class="chip free">FREE</span></div><div class=line><div><b>Music</b> · Your licensed tracks</div><span class="chip free">FREE</span></div>
<div class=row style="margin-top:14px"><div><div class=credit>Total</div><div class=total>30 credits</div></div><button class="btn primary" style="width:auto;padding:14px 28px">Create video</button></div></div></div>
<div style="margin-top:22px"><h2 style="font-size:18px">Best phones under ₹20,000 in 2027</h2>
<div style="width:100%;aspect-ratio:16/9;max-height:340px;border-radius:14px;background:linear-gradient(135deg,#1b1035,#0b3a4a);margin-top:8px;position:relative;display:grid;place-items:end center;overflow:hidden"><div style="position:absolute;inset:0;display:grid;place-items:center"><div style="width:64px;height:64px;border-radius:50%;background:rgba(255,255,255,.18);display:grid;place-items:center;font-size:26px">▶</div></div><div style="padding:0 0 22px;font-size:22px;font-weight:700;text-shadow:0 2px 8px #000">आज हम देखेंगे बजट में सबसे अच्छे फ़ोन</div></div>
<div class=row style="margin-top:10px"><span class=credit>612s · 16:9 · 1080p · 148 MB</span><span><a class="btn mini" style="width:auto;display:inline-flex">Download MP4</a> <a class="btn mini" style="width:auto;display:inline-flex">Captions .srt</a></span></div>
<p class=trust>Stock footage from Pexels. If your voice or visuals look realistic and are AI-generated, label the video as altered/synthetic when you upload it to YouTube.</p></div></section>{SAMPLE}</div>"""

DASH = f"""<div class=dash><div class=row><div class=brand><span class=logo></span>CreatorFlow</div><a class="btn primary mini">Open Studio →</a><div class=credit>Hi Priya · <b>20</b> credits <button class="btn mini" style="width:auto;margin-left:8px">Sign out</button></div></div>
<section class=card><h2>New video</h2><p class=hint>See exactly what each step costs before anything runs.</p><div class=stack><label>Length: 8 min (max 30)<input type=range min=1 max=30 value=8></label><label>Language<select><option>हिन्दी</option></select></label>
<div class=seg><button aria-pressed=false>Free</button><button aria-pressed=true>Balanced</button><button aria-pressed=false>Best</button></div></div>
<div style="margin-top:18px"><div class=line><div><b>Research</b> · YouTube Data API + Google Trends</div><span class="chip free">FREE</span></div><div class=line><div><b>Script</b> · Claude (premium script)</div><span class="chip paid">PAID · 8</span></div><div class=line><div><b>Voice</b> · ElevenLabs (Eleven v3)</div><span class="chip paid">PAID · 24</span></div>
<div class=row style="margin-top:16px"><div><div class=credit>Total</div><div class=total>32 credits</div></div><a class="btn primary" style="width:auto;padding:14px 28px">Start in Studio →</a></div></div></section>
<section class=card><h2>Buy credits</h2><p class=hint>Credits are added after the payment is confirmed. Unused credits never expire.</p><div class=grid2>
<article class=topic><h3>Starter</h3><p>100 credits</p><div class=stack><button class="btn mini" style="width:100%">Card · $9.00</button><button class="btn primary mini" style="width:100%">UPI / Card · ₹499</button></div></article>
<article class=topic><h3>Creator</h3><p>500 credits</p><div class=stack><button class="btn mini" style="width:100%">Card · $39.00</button><button class="btn primary mini" style="width:100%">UPI / Card · ₹1999</button></div></article>
<article class=topic><h3>Studio</h3><p>2000 credits</p><div class=stack><button class="btn mini" style="width:100%">Card · $129.00</button><button class="btn primary mini" style="width:100%">UPI / Card · ₹6999</button></div></article></div><p class=trust>Prices shown are placeholders.</p></section></div>"""

PUBLISH = f"""<div class=dash>{HEAD(RIGHT)}<div class=stepper>{''.join(f'<button {"aria-current=step" if k==4 else ""}>{n}</button>' for k,n in enumerate(["1 · Channel","2 · Topics","3 · Script","4 · Video","5 · Publish"]))}</div><div class=stack>
<section class=card><div class=row><div><h2>1 · Title, description &amp; tags</h2><p class=hint>Written in the video's language. Chapters and credits are added for you.</p></div><button class="btn primary mini" style="width:auto">Regenerate · 1 credit</button></div><div class=stack>
<div><div class=credit>Title options (tap to use)</div><div class=steps><span class=pill>Best phones under ₹20,000: honest ranking</span><span class=pill>₹20,000 में सबसे अच्छा फ़ोन कौन सा?</span><span class=pill>Budget phone guide 2027</span></div></div>
<label>Title (41/100)<input value="Best phones under ₹20,000: honest ranking"></label>
<label>Description<textarea style="min-height:190px">Looking for a phone that does not break the bank? We compare the best options under ₹20,000 and tell you who each one is for.

Chapters:
0:00 Intro
1:20 How we tested
3:45 Best overall
6:10 Best camera
8:30 Verdict

Footage: Pexels (pexels.com) - Sample Author
This video uses AI-generated narration.
#phones #budget #tech</textarea></label></div></section>
<section class=card><h2>2 · Thumbnail</h2><p class=hint>Three free designs from your video's frames. Optionally add one AI-made background.</p><div class=grid2>
{''.join(f'<div style="border:{"2px solid var(--ok)" if k==0 else "1px solid var(--line)"};border-radius:12px;aspect-ratio:16/9;background:linear-gradient(135deg,{c});position:relative;overflow:hidden"><div style="position:absolute;left:0;right:0;bottom:0;height:50%;background:rgba(0,0,0,.45)"></div><div style="position:absolute;left:5%;bottom:8%;font-weight:900;font-size:30px;line-height:1.05;color:{col};text-shadow:0 0 0 #000,2px 2px 0 #000,-2px -2px 0 #000,2px -2px 0 #000,-2px 2px 0 #000">{t}</div></div>' for k,(c,col,t) in enumerate([("#1b1035,#0b3a4a","#fff","सबसे अच्छे<br>फ़ोन"),("#3a1030,#7a2a2a","#ffd400","सच क्या<br>है?"),("#0b3a4a,#16604a","#66e0ff","₹20,000<br>में")]))}</div></section>
<section class=card><h2>3 · Publish to YouTube</h2><div class=stack><label>Visibility<select><option>Private (recommended: review first)</option></select></label><label>Schedule (optional, uploads as private then goes live)<input value="17 Dec 2026, 7:00 PM"></label>
<label style="display:flex;gap:10px"><input type=checkbox checked style="width:auto"><span>This video contains realistic AI-generated voice or visuals (YouTube asks creators to disclose this)</span></label>
<button class="btn primary">Review &amp; publish</button><p class=trust style="text-align:left">Nothing is posted until you confirm on the next screen.</p></div></section></div>{SAMPLE}</div>"""

AUTOPILOT = f"""<div class=dash><div class=row><div class=brand><span class=logo></span>Autopilot</div><a class="btn mini" style="width:auto">← Studio</a></div>
<section class=card><div class=row><div><h2>My channel</h2><p class=hint>Every run: analyse your channel → pick a trending topic → write → make the video → title &amp; thumbnail → publish → email you a report. No clicks.</p></div><span class="chip free">ON</span></div><div class=stack>
<div class=grid2><label>Start at (local time)<input value="07:00 AM"></label><label>Go live at (optional)<input value="08:00 AM"></label></div>
<div><div class=credit>Days</div><div class=steps>{''.join(f'<span class=pill style="{"border-color:var(--accent2);background:rgba(124,92,255,.25);color:#fff" if i<6 else ""}">{d}</span>' for i,d in enumerate(["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]))}</div></div>
<div class=grid2><label>Language<select><option>हिन्दी</option></select></label><label>Length: 8 min<input type=range min=1 max=30 value=8></label></div>
<div><div class=credit>Publish to</div><div class=steps><span class=pill style="border-color:var(--accent2);background:rgba(124,92,255,.25);color:#fff">YouTube</span><span class=pill>Instagram Reels (needs 9:16)</span></div></div>
<label>Credit budget per run<input value="100"></label>
<div><div class=credit>Before you switch it on</div><div class=line><div>✅ Email confirmed</div></div><div class=line><div>✅ YouTube connected for channel analysis</div></div><div class=line><div>✅ YouTube uploads allowed</div></div><div class=line><div>✅ Credits available (240)</div></div></div>
<div class=row><button class="btn mini" style="width:auto">Save</button><div style="display:flex;gap:8px"><button class="btn mini" style="width:auto">Run now (test)</button><button class="btn primary mini" style="width:auto">Turn off</button></div></div></div>
<div style="margin-top:20px"><div class=credit>Recent runs</div><div class=line><div>17 Dec, 07:00 · <b>done</b> · 41 credits<small>✓ analyze  ✓ topic: Best phones under ₹20,000  ✓ script  ✓ video 612s  ✓ seo  ✓ thumbnail  ✓ youtube: scheduled for 08:00</small></div></div>
<div class=line><div>16 Dec, 07:00 · <b>done</b> · 39 credits</div></div></div></section>{SAMPLE}</div>"""

ACCOUNT = f"""<div class=dash><div class=row><div class=brand><span class=logo></span>Account</div><a class="btn mini" style="width:auto">← Studio</a></div>
<section class=card style="border-color:var(--accent2)"><h2>Merge accounts?</h2><p class=hint>The account you just connected already exists in CreatorFlow as a separate account (for example you signed up with Instagram earlier). Merging moves its videos, scripts, credits and connections into this account, then removes the duplicate.</p><div class=row><button class="btn mini" style="width:auto">Not now</button><button class="btn primary mini" style="width:auto">Yes, merge them</button></div></section>
<section class=card><h2>Email</h2><p class=hint>You signed in with a social account, so we have no email for you yet. Add one to receive Autopilot reports and to recover your account.</p><div class=stack><input placeholder="you@example.com"><button class="btn primary mini" style="width:auto">Add email</button></div></section>
<section class=card><h2>Connected accounts</h2><p class=hint>One CreatorFlow account can connect your YouTube and Instagram even if they use different email addresses.</p>
<div class=line><div><b>YouTube (Google)</b><small>Desi Tech Talks</small></div><button class="btn mini" style="width:auto">Disconnect</button></div><div class=line><div><b>Instagram</b><small>@desitechtalks</small></div><button class="btn mini" style="width:auto">Disconnect</button></div><p class=trust style="text-align:left">Both are connected to this one account.</p></section>
<section class=card><h2>Your own API keys (optional)</h2><p class=hint>Bring your own key and that step costs you 0 credits: you pay the provider directly. Keys are stored encrypted.</p>
<div class=line><div><b>ElevenLabs (voice)</b><small>Connected ••••4f2a</small></div><button class="btn mini" style="width:auto">Remove</button></div><div class=line><div><b>Runway (AI video clips)</b><small>Using CreatorFlow's</small></div><div style="display:flex;gap:6px"><input style="width:130px;padding:8px" placeholder="Paste key"><button class="btn mini" style="width:auto">Save</button></div></div></section></div>"""

SHOTS = [("1-login-desktop", LOGIN, 1280, 800, 1, True), ("2-login-mobile", LOGIN, 390, 900, 2, True), ("3-dashboard", DASH, 1280, 1000, 1, False),
         ("4-studio-channel", CHANNEL, 1280, 980, 1, False), ("5-studio-topics", TOPICS, 1280, 900, 1, False), ("6-studio-video", VIDEO, 1280, 1180, 1, False), ("7-studio-publish", PUBLISH, 1280, 1500, 1, False), ("8-autopilot", AUTOPILOT, 1280, 1300, 1, False), ("9-account", ACCOUNT, 1280, 1100, 1, False)]
with sync_playwright() as p:
    b = p.chromium.launch()
    for name, body, w, h, scale, hero in SHOTS:
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale if w > 500 else 2)
        pg.set_content(page(body, w, h)); pg.wait_for_timeout(300)
        pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True); pg.close(); print("saved", name)
    b.close()
