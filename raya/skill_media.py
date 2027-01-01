"""Local HTML, layout checks and silent or WAV-backed animation. No shell."""
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import shutil
import math
import os
import re
import tempfile
import wave

from .core import require, text_field

PALETTES = {
    "deniz": ("#082d40", "#e9f7f7", "#79eed3"),
    "bakir": ("#45251f", "#fff4e8", "#ffbc83"),
    "gece": ("#211b48", "#f3f1ff", "#cabaff"),
}


def designs(data):
    title = escape(text_field(data["title"], "title", 160))
    intro = escape(text_field(data["intro"], "intro", 1600))
    items = data["items"]
    require(isinstance(items, list) and 1 <= len(items) <= 12, "1–12 kart gerekli")
    cards = "".join(f'<li><b>{i:02}</b>{escape(text_field(s,"item",300))}</li>'
                    for i, s in enumerate(items, 1))
    pages = {}
    for index, (name, (dark, pale, accent)) in enumerate(PALETTES.items()):
        layout = ("text-align:left", "text-align:center", "border-left:10px solid var(--accent)")[index]
        pages[name] = f"""<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
:root{{--ink:{dark};--paper:{pale};--accent:{accent}}}
*{{box-sizing:border-box}} body{{margin:0;color:var(--ink);background:var(--paper);
font:18px/1.55 system-ui;overflow-wrap:anywhere}}main{{max-width:1120px;margin:auto;padding:4vw}}
header{{{layout};padding:clamp(22px,6vw,86px);background:var(--ink);color:var(--paper);
border-radius:{[24,0,12][index]}px}}h1{{font-size:clamp(2.25rem,7vw,5.8rem);
line-height:1.08;margin:0;letter-spacing:-.045em}}p{{max-width:58ch;margin:1.6em auto 2em 0}}
a{{display:inline-block;background:var(--accent);color:var(--ink);padding:.6em 1em;
border-radius:8px;font-weight:bold}}a:focus-visible{{outline:3px solid white;outline-offset:5px}}
ul{{padding:0;display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr))}}
li{{padding:1.2em;background:white;list-style:none;border-top:4px solid var(--ink);min-width:0}}
b{{display:block;font-size:.85em;margin-bottom:1em}}
</style></head><body><main><header><h1>{title}</h1><p>{intro}</p>
<a href="#details">Ayrıntıları gör ↓</a></header><section id="details" tabindex="-1">
<h2>Öne çıkanlar</h2><ul>{cards}</ul></section></main></body></html>"""
    return pages


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.links, self.issues, self.tags = set(), [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        a = dict(attrs)
        if "id" in a:
            if a["id"] in self.ids:
                self.issues.append("Yinelenen id " + str(a["id"]))
            self.ids.add(a["id"])
        if tag == "a":
            href = a.get("href") or ""
            if not href or href == "#":
                self.issues.append("Boş bağlantı")
            elif href.startswith("#"):
                self.links.append(href[1:])
        if tag == "img" and "alt" not in a:
            self.issues.append("Görsel açıklaması eksik")
        if tag == "meta" and a.get("name") == "viewport":
            self.tags.append("viewport")
        if tag == "html" and not a.get("lang"):
            self.issues.append("Dil eksik")


def audit(html, browser=False):
    parser = Audit()
    parser.feed(text_field(html, "html", 500000))
    parser.close()
    issues = parser.issues
    issues.extend("Eksik öğe " + s for s in ("title", "viewport", "h1") if s not in parser.tags)
    issues.extend("Hedef yok #" + s for s in parser.links if s not in parser.ids)
    result = dict(issues=issues, browser="NOT_RUN", static="FAIL" if issues else "PASS")
    if browser:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            channel = "msedge" if os.name == "nt" else None
            if channel is None and not Path(pw.chromium.executable_path).is_file() and shutil.which("google-chrome"):
                channel = "chrome"
            client = pw.chromium.launch(channel=channel)
            try:
                context = client.new_context(offline=True, java_script_enabled=False,
                                             service_workers="block", accept_downloads=False)
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                page.set_default_timeout(5000)
                scans = []
                for width in (390, 1280):
                    page.set_viewport_size({"width": width, "height": 820})
                    page.set_content(html, wait_until="domcontentloaded")
                    stats = page.evaluate("""() => {
                        const root = document.documentElement;
                        const viewport = root.clientWidth;
                        const oversized = Array.from(document.querySelectorAll('body *'))
                            .filter(node => {
                                const rect = node.getBoundingClientRect();
                                return rect.width > 0 && rect.height > 0 &&
                                    (rect.left < -1 || rect.right > viewport + 1);
                            });
                        const buttons = Array.from(document.querySelectorAll("button"))
                            .filter(node => node.matches(":disabled") ||
                                (!node.form && !node.hasAttribute("onclick") &&
                                 !node.hasAttribute("popovertarget")));
                        return {overflow: Math.max(root.scrollWidth, document.body.scrollWidth)
                                          > viewport + 1,
                                outside_viewport: oversized.length, review_buttons: buttons.length};
                    }""")
                    scans.append(dict(width=width, **stats))
                result["browser"] = scans
            finally:
                client.close()
    return result


def storyboard(data, wav=None):
    lines = data["scenes"]
    require(isinstance(lines, list) and 1 <= len(lines) <= 32, "1–32 sahne gerekli")
    for line in lines:
        text_field(line, "scene", 110)
    seconds = data.get("seconds", 8)
    if wav is not None:
        with wave.open(str(wav), "rb") as w:
            require(w.getsampwidth() == 2 and w.getnchannels() in (1, 2)
                    and w.getframerate() in (16000, 22050, 24000, 32000, 44100, 48000),
                    "16 bit PCM WAV, mono veya stereo gerekli")
            seconds = w.getnframes()/w.getframerate()
    require(type(seconds) in (int, float) and len(lines) * 0.5 <= seconds <= 120,
            "Her sahne en az yarım saniye, toplam en fazla 120 saniye")
    frames = round(seconds*30)
    weights = [len(x.split()) or 1 for x in lines]
    cuts = [i*15 + round((frames-15*len(lines))*sum(weights[:i])/sum(weights))
            for i in range(len(lines)+1)]
    return [dict(text=s, start=cuts[i], end=cuts[i+1]) for i, s in enumerate(lines)]


def frame(scene, number, size):
    from PIL import Image, ImageDraw, ImageFont
    w, h = size
    unit = min(size)/540
    t = number/30
    u = (number-scene["start"])/max(1, scene["end"]-scene["start"]-1)
    canvas = Image.new("RGB", size, "#0c2040")
    draw = ImageDraw.Draw(canvas)
    def dot(x, y, radius, color):
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)
    mint = "#68f7cc"
    dot(w*.78, h*.47, unit*58, "#ffbe74")
    for layer, shade in enumerate(("#173661", "#244773")):
        for j in range(-1, 13):
            px = j*w/10 - (t*unit*(10+layer*14)) % (w/10)
            draw.rectangle((px, h*.65-unit*(65+35*math.sin(j*4+layer)), px+w*.083, h*.73), fill=shade)
    y = h*.73
    draw.line((0,y,w,y), fill=mint, width=max(2,round(2*unit)))
    x = w*(.19+.62*u)
    phase = (number-scene["start"])*.31
    hip = y-(83+3*abs(math.sin(phase)))*unit
    def limb(points, shade):
        draw.line([(x+a*unit, hip+b*unit) for a,b in points], fill=shade,
                  joint="curve", width=max(3,round(8*unit)))
    for side, shade in ((-1, "#8bb4ce"), (1, "#ffffff")):
        s = side*math.sin(phase)
        lift = max(0, side*math.cos(phase))*17
        limb([(0,0),(s*18+9+lift*.5,39-lift*.6),(s*32,(y-hip)/unit-lift),
              (s*32+9,(y-hip)/unit-lift)],shade)
        limb([(6,-54),(-s*23, -23),(-s*35+10,1-abs(s)*18)],shade)
    limb([(0,0),(7,-65)],"#ffffff")
    dot(x+9*unit,hip-84*unit,21*unit,mint)
    dot(x+19*unit,hip-87*unit,3*unit,"#0c2040")
    def font(n):
        for face in ("segoeuib.ttf", "DejaVuSans-Bold.ttf", "Arial.ttf"):
            try:
                return ImageFont.truetype(face, round(n*unit))
            except OSError:
                continue
        return ImageFont.load_default(size=round(n*unit))
    import textwrap
    caption = "\n".join(textwrap.wrap(scene["text"], 23))
    for n in range(38, 11, -1):
        face = font(n)
        box = draw.multiline_textbbox((0,0), caption, font=face)
        if box[2]-box[0] < .89*w and box[3]-box[1] < .30*h:
            break
    draw.multiline_text((w*.5,h*.225),caption,anchor="mm",font=face,fill="white",align="center")
    draw.rectangle((w*.07,h*.88,w*(.07+.86*u),h*.88+5*unit), fill=mint)
    return canvas


def render(data, destination, wav, check, progress):
    """Stream a frame at a time and interleave 16-bit narration without a CLI."""
    import av
    timeline = storyboard(data, wav)
    size = tuple(data.get("size", [1080,1920]))
    require(size in ((1080,1920),(1920,1080),(540,960),(320,480)), "boyut desteklenmiyor")
    total = timeline[-1]["end"]
    with av.open(str(destination), mode="w", format="mp4") as movie:
        video = movie.add_stream("libx264", rate=30)
        video.width, video.height = size
        video.pix_fmt = "yuv420p"
        video.options = {"preset": "veryfast", "crf": "19"}
        audio = None
        if wav:
            with wave.open(str(wav), "rb") as src:
                rate, channels = src.getframerate(), src.getnchannels()
                pcm = src.readframes(src.getnframes())
                require(len(pcm) == src.getnframes()*2*channels, "WAV eksik")
            audio = movie.add_stream("aac", rate=rate)
            layout = "mono" if channels == 1 else "stereo"
            audio.layout = layout
            cursor = 0
        for scene in timeline:
            for num in range(scene["start"], scene["end"]):
                check()
                image = frame(scene, num, size)
                pic = av.VideoFrame.from_image(image)
                pic.pts = num
                movie.mux(video.encode(pic))
                if audio:
                    end = len(pcm)//(2*channels) if num+1 == total else (num+1)*rate//30
                    part = av.AudioFrame(format="s16", layout=layout, samples=end-cursor)
                    part.sample_rate, part.pts = rate, cursor
                    part.planes[0].update(pcm[cursor*2*channels:end*2*channels])
                    movie.mux(audio.encode(part))
                    cursor = end
                if num % 10 == 0:
                    progress(f"{num+1} / {total}")
        movie.mux(video.encode(None))
        if audio:
            movie.mux(audio.encode(None))
    with av.open(str(destination)) as result:
        require(result.streams.video[0].frames == total and bool(result.streams.audio) == bool(wav),
                "MP4 doğrulanamadı")
    return dict(frames=total, fps=30, scenes=timeline, voice=bool(wav))


def export(key, data, destination, wav, check, progress):
    path = Path(destination)
    ext = ".mp4" if key in ("video","voice") else ".html"
    require(path.suffix.lower() == ext and not path.exists(), "Yeni bir dosya adı seçin")
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder)/("output"+ext)
        if ext == ".mp4":
            require((key == "voice") == bool(wav), "Anlatım için WAV seçin")
            info = render(data, tmp, wav, check, progress)
        else:
            page = designs(data)[data["theme"]]
            info = audit(page)
            tmp.write_text(page, encoding="utf-8")
        check()
        path.hardlink_to(tmp)
    return dict(file=str(path), **info)
