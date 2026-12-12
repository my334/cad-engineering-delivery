"""Fixed-scale vector sheets. Verify page size and rendered extents after saving."""
import math
import pymupdf
from ezdxf.addons.drawing import Frontend, layout
from ezdxf.addons.drawing.pymupdf import PyMuPdfBackend, get_coordinate_output_space

PAPER = {"A0": (1189,841), "A1": (841,594), "A2": (594,420), "A3": (420,297), "A4": (297,210)}
PT = 72/25.4


def frame(page, w, h, title, note, paper, ratio, drawing_hash):
    ink, accent = (.07,.16,.24), (.02,.38,.42)
    def point(x,y):
        return pymupdf.Point(x*PT,y*PT)

    def label(x,y,value,size,width,font="helv",color=ink):
        if not value.strip() or not value.isprintable():
            raise ValueError("A caption must be a single printable line")
        if any(ord(c)>126 for c in value):
            font = "china-s"
        face = pymupdf.Font(fontname=font)
        if any(not face.has_glyph(ord(c)) for c in value):
            raise ValueError("Missing sheet caption glyph")
        size = min(size, width*PT/face.text_length(value,fontsize=1))
        if size < 7.5:
            raise ValueError("Shorten the title or scope for this sheet")
        if font=="china-s":
            page.insert_font(fontname="CaptionCJK",fontbuffer=face.buffer)
            font="CaptionCJK"
        page.insert_text(point(x,y),value,fontsize=size,fontname=font,color=color)

    page.draw_rect(pymupdf.Rect(point(8,8),point(w-8,h-8)),color=ink,width=.8)
    y = h-31
    page.draw_line(point(8,y),point(w-8,y),color=ink,width=.8)
    for x in (w-93,w-59,w-34):
        page.draw_line(point(x,y),point(x,h-8),color=ink,width=.5)
    page.draw_rect(pymupdf.Rect(point(8,y),point(10,h-8)),color=None,fill=accent)
    label(14,y+9,title,15,w-112,"hebo")
    label(14,y+17,note,9,w-112)
    for x,name,value,width in ((w-89,"DXF  /  SHA-256",drawing_hash[:12].upper(),27),
                               (w-55,"SCALE  /  mm",ratio,18),(w-30,"SHEET",paper,18)):
        label(x,y+7,name,7.5,width,"hebo",accent)
        label(x,y+16,value,11,width,"hebo")


def plot(model, context, config, path, paper, ratio, *, caption=None, drawing_hash=None):
    if model.doc.units != 4 or paper not in PAPER:
        raise ValueError("PDF requires millimetres and a sheet from A0 through A4")
    a,b = map(float,ratio.split(":"))
    if not (0<a<math.inf and 0<b<math.inf and 0<a/b<math.inf):
        raise ValueError("Use a positive paper:model ratio, e.g. 1:2")
    scale = a/b
    # A second backend is essential because rendering the PNG transforms the recorder in place.
    backend = PyMuPdfBackend()
    from ezdxf.addons.drawing.config import BackgroundPolicy
    Frontend(context,backend,config.with_changes(background_policy=BackgroundPolicy.OFF)).draw_layout(model)
    size = backend.player().bbox().size
    w, h = PAPER[paper]
    if size.x < size.y:
        w, h = h, w
    target = [scale*size.x,scale*size.y]
    margins = layout.Margins(12,12,35,12) if caption else layout.Margins.all(5)
    if min(target)<=0 or target[0]>w-margins.left-margins.right or target[1]>h-margins.top-margins.bottom:
        raise ValueError(f"Nonzero two-dimensional extents must fit {paper} at {ratio} inside margins {margins}")
    page = layout.Page(w,h,margins=margins)
    # ezdxf 1.4.5 truncates its output space to whole points. Restore the true scale.
    factor = max(w,h)*PT/get_coordinate_output_space(page)
    raw = backend.get_pdf_bytes(page,settings=layout.Settings(fit_page=False,scale=scale*factor))
    with pymupdf.open(stream=raw,filetype="pdf") as pdf:
        p = pdf[0]
        p.set_mediabox(pymupdf.Rect(0,0,w*PT,h*PT))
        count = len(p.get_drawings())
        if caption:
            frame(p,w,h,*caption,paper,ratio,drawing_hash)
            pdf.subset_fonts()
        pdf.save(path,deflate=True)
    with pymupdf.open(path) as pdf:
        if len(pdf)!=1:
            raise ValueError("Expected one printed sheet")
        p = pdf[0]
        paths = p.get_drawings()[:count]
        if caption and drawing_hash[:12].upper() not in p.get_text():
            raise ValueError("Missing sheet identity on saved PDF")
        if not paths or p.get_images():
            raise ValueError("Expected a vector-only PDF")
        boxes = [d["rect"] for d in paths]
        left, top = min(b.x0 for b in boxes)/PT, min(b.y0 for b in boxes)/PT
        right, bottom = max(b.x1 for b in boxes)/PT, max(b.y1 for b in boxes)/PT
        extent = [right-left,bottom-top]
        sheet = [p.rect.width/PT,p.rect.height/PT]
        if (max(abs(sheet[0]-w),abs(sheet[1]-h))>.001 or min(left-margins.left,top-margins.top,w-right-margins.right,h-bottom-margins.bottom)<-.5
                or max(abs(m-n) for m,n in zip(extent,target))>.1):
            raise ValueError(f"PDF size or vector extent mismatch: expected {target}, observed {extent} mm")
    return dict(status="PASS", paper=paper, scale=ratio, caption=caption, page_mm=sheet, vector_paths=len(paths),
                target_extent_mm=target, measured_extent_mm=extent, extent_tolerance_mm=0.1,
                scope="black modelspace vector geometry and sheet size; no printer or CTB verification")
