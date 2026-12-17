#!/usr/bin/env python3
"""Build the public academic website from the public-only CMS snapshot.
No runtime JavaScript, spreadsheet access, or external API calls are required.
"""
from __future__ import annotations
import argparse, hashlib, html, json, posixpath, re, shutil
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from PIL import Image, ImageOps, UnidentifiedImageError

NEWS_PAGE_SIZE = 10
PAGES = {
    "home": ("Home", "ホーム"), "news": ("News", "近況"), "research": ("Research", "研究"),
    "publications": ("Publications", "論文"), "presentations": ("Presentations", "学会発表"),
    "grants": ("Grants & Awards", "研究費・受賞"), "cv": ("CV", "経歴"), "contact": ("Contact", "連絡先"),
}
GROUPS = {
    "Refereed": ("Refereed / Submitted", "査読付き・投稿中"), "Non-Refereed": ("Non-refereed", "査読なし"),
    "Upcoming": ("Upcoming", "発表予定"), "International": ("International", "国際学会"),
    "Domestic": ("Domestic", "国内学会"), "Seminar": ("Seminars", "セミナー"),
}
IMAGE_PATH = re.compile(r"^images/[0-9a-f]{64}\.(?:png|jpg|gif|webp|avif|bmp)$")
HASH = re.compile(r"^[0-9a-f]{64}$")
def esc(v): return html.escape(str(v if v is not None else ""), quote=True)
def tr(pair,lang): return pair[lang == "ja"]
def local(row,key,lang):
    a,b=("jp","en") if lang=="ja" else ("en","jp")
    return row.get(key+"_"+a) or row.get(key+"_"+b) or ""
def rel(current,target):
    return posixpath.relpath(target, posixpath.dirname(current) or ".")
def path_for(lang,route): return ("ja/" if lang=="ja" else "")+route
def safe_external(value, image=False):
    try:
        u=urlsplit(str(value or ""))
        if u.scheme in ("http","https") and u.netloc:return str(value)
        if not image and u.scheme=="mailto" and u.path:return str(value)
    except ValueError:pass
    return ""
def text(cls,value):
    return f'<p class="{cls}">{esc(value)}</p>' if str(value or "").strip() else ""
def tags(v):
    items=[x.strip() for x in str(v or "").split(",") if x.strip()]
    return '<div class="tags">'+''.join(f'<span class="tag">{esc(x)}</span>' for x in items)+'</div>' if items else ""
def ext_link(label,value):
    u=safe_external(value)
    return f'<a href="{esc(u)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>' if u else ""
def links(row,lang):
    doi=str(row.get("doi") or "").strip()
    if re.match(r"^10\.\d{4,9}/\S+$",doi):doi="https://doi.org/"+doi
    a=[ext_link(tr(("Website","ウェブサイト"),lang),row.get("external_url")),ext_link("PDF",row.get("pdf_url")),ext_link("DOI",doi)]
    return '<div class="links">'+''.join(x for x in a if x)+'</div>' if any(a) else ""
def section(title,inner):return f'<section class="section"><h2>{esc(title)}</h2>{inner}</section>'
def heading(title):return f'<h1 class="page-title">{esc(title)}</h1>'
def empty(lang):return text("empty",tr(("No entries yet.","掲載情報はまだありません。"),lang))
def action(label,current,target,cls="action"):
    return f'<a class="{cls}" href="{esc(rel(current,target))}">{esc(label)}</a>'
def grouped(rows,keys,renderer,lang):
    if not rows:return empty(lang)
    cats=list(dict.fromkeys([*keys,*[r.get("category") or "Other" for r in rows]]))
    return ''.join(section(tr(GROUPS.get(k,(k,k)),lang),''.join(renderer(r) for r in rows if (r.get("category") or "Other")==k)) for k in cats if any((r.get("category") or "Other")==k for r in rows))

class Builder:
    def __init__(self,src,out,css):
        self.src=src;self.out=out;self.css=css
        self.data=json.loads((src/"site.json").read_text(encoding="utf-8"))
        self.profile=self.data.get("profile",{})
        self.news=self.data.get("news",[])
        self.images={}
        self.news_keys=[]
        seen=set()
        for i,row in enumerate(self.news):
            uid=str(row.get("id") or "")
            # Stable detail URL for unique IDs; deterministic fallback for legacy missing/duplicate IDs.
            key=hashlib.sha256((uid if uid and uid not in seen else f"{uid}|{i}|{row.get('date','')}").encode()).hexdigest()[:20]
            if uid:seen.add(uid)
            self.news_keys.append(key)
        self.total=max(1,(len(self.news)+NEWS_PAGE_SIZE-1)//NEWS_PAGE_SIZE)
        self.image_cache=css.parent/".image-cache"
        self.image_cache.mkdir(parents=True,exist_ok=True)
        self.out.mkdir(parents=True,exist_ok=True)
        (self.out/"assets").mkdir(exist_ok=True)
        css_data=css.read_bytes()
        self.css_name="assets/style-"+hashlib.sha256(css_data).hexdigest()[:12]+".css"
        (self.out/self.css_name).write_bytes(css_data)
    def image(self,source,kind,current):
        if not source:return ("",None,None)
        source=str(source)
        if not IMAGE_PATH.fullmatch(source):
            return (safe_external(source,True),None,None)
        key=(source,kind)
        if key not in self.images:
            p=self.src/source
            if not p.is_file():raise ValueError("Missing published image: "+source)
            # Exact published research images are preserved for scientific detail.
            digest=p.stem
            if kind=="research":
                dest=f"assets/{digest}{p.suffix}"
                shutil.copyfile(p,self.out/dest)
                try:
                    with Image.open(p) as im:w,h=im.size
                except (UnidentifiedImageError,OSError):w=h=None
            else:
                cached=self.image_cache/f"{digest}-{kind}-v1.webp"
                if cached.is_file():
                    dest=f"assets/{digest}-{kind}.webp"
                    shutil.copyfile(cached,self.out/dest)
                    with Image.open(cached) as im:w,h=im.size
                    self.images[key]=(dest,w,h)
                    return (rel(current,dest),w,h)
                with Image.open(p) as original:
                    original.load()
                    if getattr(original,"is_animated",False) and kind=="detail":
                        dest=f"assets/{digest}{p.suffix}"
                        shutil.copyfile(p,self.out/dest)
                        w,h=original.size
                    else:
                        im=ImageOps.exif_transpose(original)
                        bound={"portrait":600,"thumb":480,"detail":1800}[kind]
                        im.thumbnail((bound,bound),Image.Resampling.LANCZOS)
                        w,h=im.size
                        if im.mode not in ("RGB","RGBA"):
                            im=im.convert("RGBA" if "transparency" in im.info else "RGB")
                        dest=f"assets/{digest}-{kind}.webp"
                        im.save(self.out/dest,"WEBP",quality=86 if kind!="thumb" else 80,method=5)
                        shutil.copyfile(self.out/dest,cached)
            self.images[key]=(dest,w,h)
        dest,w,h=self.images[key]
        return (rel(current,dest),w,h)
    def img(self,source,kind,current,cls,alt,priority=False):
        u,w,h=self.image(source,kind,current)
        if not u:return ""
        wh=f' width="{w}" height="{h}"' if w and h else ""
        load='loading="eager" fetchpriority="high"' if priority else 'loading="lazy" decoding="async"'
        return f'<img class="{cls}" src="{esc(u)}" alt="{esc(alt)}"{wh} {load}>'
    def title(self,lang):return local(self.profile,"name",lang) or "Reiji Arai"
    def news_path(self,lang,index):return path_for(lang,f"news/articles/{self.news_keys[index]}/index.html")
    def archive_path(self,lang,p):return path_for(lang,"news/index.html" if p==1 else f"news/page/{p}/index.html")
    def nav_path(self,lang,key):return path_for(lang,"index.html" if key=="home" else key+"/index.html")
    def write(self,lang,route,active,title,inner):
        current=path_for(lang,route)
        alternate=path_for("en" if lang=="ja" else "ja",route)
        links_html=''.join(f'<a href="{esc(rel(current,self.nav_path(lang,k)))}"'+(' class="active" aria-current="page"' if k==active else "")+f'>{esc(tr(v,lang))}</a>' for k,v in PAGES.items())
        alternate_link=rel(current,alternate)
        lang_html=f'<a href="{esc(alternate_link if lang=="ja" else rel(current,current))}"'+(' class="active" aria-current="page"' if lang=="en" else '')+'>EN</a>'+f'<a href="{esc(alternate_link if lang=="en" else rel(current,current))}"'+(' class="active" aria-current="page"' if lang=="ja" else '')+'>JP</a>'
        page_title = "R. Arai | Website"
        contents=f'''<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(page_title)}</title><link rel="stylesheet" href="{esc(rel(current,self.css_name))}"><link rel="alternate" hreflang="{'en' if lang=='ja' else 'ja'}" href="{esc(alternate_link)}"></head><body><header class="header"><div class="shell"><div class="header-inner"><div class="language" aria-label="Language">{lang_html}</div></div><nav class="nav" aria-label="Main navigation">{links_html}</nav></div></header><main class="shell">{inner}</main><footer class="footer"><div class="shell">© {esc(self.data.get("year",""))} {esc(self.title(lang))}</div></footer></body></html>'''
        # Collapse only inter-element whitespace, preserving data and text literally.
        p=self.out/current;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(contents,encoding="utf-8")
    def publication(self,r,lang):
        return '<article class="list-item">'+text("meta",r.get("year"))+f'<h3>{esc(local(r,"title",lang))}</h3>'+text("copy",r.get("authors"))+text("meta"," · ".join(str(r.get(k)) for k in ["journal","volume_page"] if r.get(k)))+text("status",local(r,"status",lang))+links(r,lang)+'</article>'
    def presentation(self,r,lang):
        title=local(r,"title",lang)
        return '<article class="list-item">'+text("meta"," · ".join(str(x) for x in [r.get("date"),r.get("format"),local(r,"location",lang)] if x))+f'<h3>{esc(title or local(r,"conference",lang))}</h3>'+(text("copy",local(r,"conference",lang)) if title else "")+links(r,lang)+'</article>'
    def record(self,r,lang):
        return '<article class="list-item">'+text("meta",local(r,"date",lang) or r.get("date"))+f'<h3>{esc(local(r,"title",lang))}</h3>'+text("copy",local(r,"description",lang))+(text("status",tr(("Current","現在"),lang)) if r.get("is_current") else "")+'</article>'
    def home(self,lang):
        current=self.nav_path(lang,"home");p=self.profile
        portrait=self.img(p.get("portrait_url"),"portrait",current,"portrait",self.title(lang),True) or '<div class="portrait placeholder">RA</div>'
        affiliation=lambda i:p.get("affiliation_"+("jp" if lang=="ja" else "en")+"_"+str(i)) or p.get("affiliation_en_"+str(i))
        hero='<section class="hero"><div>'+text("eyebrow",local(p,"field",lang))+f'<h1>{esc(self.title(lang))}</h1>'+text("lead",p.get("catchphrase"))+text("affiliation",affiliation(1))+text("affiliation",affiliation(2))+'</div>'+portrait+'</section>'
        rows=''.join('<article class="list-item news-item">'+text("meta",r.get("date"))+f'<h3>{action(local(r,"title",lang) or tr(("Untitled news","無題の近況"),lang),current,self.news_path(lang,i),"news-title-button")}</h3></article>' for i,r in enumerate(self.news[:5]))
        if rows:rows+='<div class="links">'+action(tr(("View all News","すべての近況を見る"),lang),current,self.archive_path(lang,1))+'</div>'
        self.write(lang,"index.html","home",tr(("Astronomy","天文学"),lang),hero+section(tr(("About me","自己紹介"),lang),text("copy",local(p,"about",lang))+tags(p.get("keywords")))+section(tr(("News","近況"),lang),rows or empty(lang)))
    def archive(self,lang,p):
        route="news/index.html" if p==1 else f"news/page/{p}/index.html"
        current=path_for(lang,route)
        rows=[]
        for i in range((p-1)*NEWS_PAGE_SIZE,min(p*NEWS_PAGE_SIZE,len(self.news))):
            r=self.news[i];title=local(r,"title",lang) or tr(("Untitled news","無題の近況"),lang)
            thumb=self.img(r.get("image_url"),"thumb",current,"news-thumb","")
            href=rel(current,self.news_path(lang,i))
            rows.append(f'<article class="news-card"><a class="news-card-button news-card-link" href="{esc(href)}">'+thumb+'<span class="news-card-content">'+(f'<span class="news-card-date">{esc(r["date"])}</span>' if r.get("date") else '')+f'<span class="news-card-title">{esc(title)}</span></span><span class="news-card-arrow" aria-hidden="true">›</span></a></article>')
        pagination=""
        if self.total>1:
            prev=action(tr(("Previous","前へ"),lang),current,self.archive_path(lang,p-1)) if p>1 else f'<span class="action pagination-disabled">{esc(tr(("Previous","前へ"),lang))}</span>'
            nxt=action(tr(("Next","次へ"),lang),current,self.archive_path(lang,p+1)) if p<self.total else f'<span class="action pagination-disabled">{esc(tr(("Next","次へ"),lang))}</span>'
            pagination=f'<nav class="news-pagination" aria-label="{esc(tr(("News pages","近況のページ切り替え"),lang))}">{prev}<span class="meta">{p} / {self.total}</span>{nxt}</nav>'
        inner=heading(tr(("News","近況"),lang))+text("news-archive-intro",tr(("Research updates, events and announcements.","研究活動・学会発表・お知らせなどの近況を掲載しています。"),lang))+('<div class="news-list">'+''.join(rows)+'</div>' if rows else empty(lang))+pagination
        self.write(lang,route,"news",tr(("News","近況"),lang),inner)
    def detail(self,lang,i):
        route=f"news/articles/{self.news_keys[i]}/index.html";current=path_for(lang,route);r=self.news[i]
        title=local(r,"title",lang) or tr(("Untitled news","無題の近況"),lang)
        back='<div class="news-back">'+action(tr(("← Back to Home","← ホームへ戻る"),lang),current,self.nav_path(lang,"home"))+" "+action(tr(("← Back to News","← 近況一覧へ"),lang),current,self.archive_path(lang,i//NEWS_PAGE_SIZE+1))+'</div>'
        pic=self.img(r.get("image_url"),"detail",current,"news-detail-image",title)
        nav=""
        if len(self.news)>1:
            prev=action(tr(("← Newer article","← 新しい記事"),lang),current,self.news_path(lang,i-1)) if i>0 else ""
            nxt=action(tr(("Older article →","古い記事 →"),lang),current,self.news_path(lang,i+1)) if i+1<len(self.news) else ""
            nav=f'<div class="news-detail-nav">{prev}{nxt}</div>'
        self.write(lang,route,"news",title,'<article class="news-detail">'+back+text("meta",r.get("date"))+heading(title)+pic+text("copy",local(r,"description",lang))+links(r,lang)+nav+'</article>')
    def other(self,lang,key):
        d=self.data;current=self.nav_path(lang,key);title=tr(PAGES[key],lang);inner=heading(title)
        if key=="research":
            cards=[]
            for r in d.get("research",[]):
                image=self.img(r.get("image_url"),"research",current,"research-image",local(r,"caption",lang) or local(r,"title",lang))
                fig=('<figure class="research-figure">'+image+(f'<figcaption>{esc(local(r,"caption",lang))}</figcaption>' if local(r,"caption",lang) else '')+'</figure>') if image else ""
                cards.append('<article class="card">'+text("eyebrow",r.get("category"))+f'<h3>{esc(local(r,"title",lang))}</h3>'+text("status",r.get("status"))+text("copy",local(r,"description",lang))+fig+tags(r.get("keywords"))+'</article>')
            inner+=('<div class="cards research-cards">'+''.join(cards)+'</div>') if cards else empty(lang)
        elif key=="publications":
            inner+=grouped(d.get(key,[]),["Refereed","Non-Refereed"],lambda r:self.publication(r,lang),lang)
        elif key=="presentations":
            inner+=grouped(d.get(key,[]),["Upcoming","International","Domestic","Seminar"],lambda r:self.presentation(r,lang),lang)
        elif key=="grants":
            for k,title_pair in [("grants",("Grants","研究助成")),("awards",("Awards","受賞"))]:inner+=section(tr(title_pair,lang),''.join(self.record(r,lang) for r in d.get(k,[])) or empty(lang))
        elif key=="cv":
            for k,title_pair in [("education",("Education","学歴")),("experiences",("Research experience","研究歴"))]:
                records=''.join(self.record(r,lang) for r in d.get(k,[]));inner+=section(tr(title_pair,lang),'<div class="timeline">'+records+'</div>' if records else empty(lang))
            skills=d.get("skills",[])
            if skills:
                cats=list(dict.fromkeys(r.get("category") for r in skills))
                inner+=section(tr(("Skills","スキル"),lang),''.join(text("meta",cat)+tags(",".join(str(r.get("name") or "") for r in skills if r.get("category")==cat)) for cat in cats))
            cv=[r for r in d.get("links",[]) if r.get("category")=="CV_PDF"]
            if cv:inner+=section(tr(("Download CV","CVのダウンロード"),lang),''.join(ext_link(local(r,"title",lang) or "CV (PDF)",r.get("external_url")) for r in cv))
        elif key=="contact":
            rows=[r for r in d.get("links",[]) if r.get("category")!="CV_PDF"]
            inner+=''.join('<article class="list-item">'+f'<h3>{esc(local(r,"title",lang))}</h3>'+text("copy",local(r,"value",lang))+ext_link(tr(("Open link","リンクを開く"),lang),r.get("external_url"))+'</article>' for r in rows) or empty(lang)
        self.write(lang,key+"/index.html",key,title,inner)
    def build(self):
        for lang in ("en","ja"):
            self.home(lang)
            for p in range(1,self.total+1):self.archive(lang,p)
            for i in range(len(self.news)):self.detail(lang,i)
            for key in PAGES:
                if key not in ("home","news"):self.other(lang,key)
        print(f"Built {len(list(self.out.rglob('*.html')))} static pages, {len(self.images)} image variants, {len(self.news)} News articles.")
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--cms",type=Path,default=Path("cms"))
    p.add_argument("--out",type=Path,default=Path("dist"))
    p.add_argument("--css",type=Path,default=Path(__file__).with_name("style.css"))
    a=p.parse_args()
    if a.out.exists():shutil.rmtree(a.out)
    Builder(a.cms,a.out,a.css).build()
    shutil.copy2(Path(__file__).with_name("google760345ee994c3321.html"), a.out)
if __name__=="__main__":main()
