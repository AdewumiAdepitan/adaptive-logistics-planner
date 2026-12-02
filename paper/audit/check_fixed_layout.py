"""Check fixed-object order, render the main paper, and create a QA contact sheet."""
from pathlib import Path
import json
import logging
import re
import subprocess
from pypdf import PdfReader
from PIL import Image,ImageOps,ImageDraw

REV=Path(__file__).resolve().parents[1]
WORK=REV.parents[2]
OUT=REV/'audit/layout_20261202'
PREVIEW=WORK/'tmp/pdfs/fixed_layout_20261202'
POPPLER=Path('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies/native/poppler/Library/bin/pdftoppm.exe')

if __name__=='__main__':
    logging.disable(50);OUT.mkdir(exist_ok=True);PREVIEW.mkdir(parents=True,exist_ok=True)
    pdf=PdfReader(REV/'main.pdf')
    aux=(REV/'main.aux').read_text(encoding='utf-8')
    labels={k:{'number':n,'page':int(p)} for k,n,p in re.findall(r'\\newlabel\{((?:tab|fig):[^}]+)\}\{\{([^}]+)\}\{(\d+)\}',aux)}
    for prefix in ['tab:','fig:']:
        values=sorted([v for k,v in labels.items() if k.startswith(prefix)],key=lambda v:int(v['number']))
        assert [v['page'] for v in values]==sorted(v['page'] for v in values), values
    assert 'fig:budget-main' in labels and 'tab:budget-main' in labels
    log=(REV/'main.log').read_text(encoding='utf-8',errors='replace')
    assert 'Overfull \\' not in log
    assert 'There were undefined references' not in log
    subprocess.run([str(POPPLER),'-scale-to','1200','-png',str(REV/'main.pdf'),str(PREVIEW/'main')],check=True,capture_output=True)
    digits=len(str(len(pdf.pages)))
    images=[PREVIEW/f'main-{i:0{digits}d}.png' for i in range(1,len(pdf.pages)+1)]
    assert len(images)==len(pdf.pages)
    thumb_width=280;thumb_height=380
    contact=Image.new('RGB',(4*thumb_width,((len(images)+3)//4)*thumb_height),'#d7dde1')
    draw=ImageDraw.Draw(contact)
    for i,path in enumerate(images):
        picture=Image.open(path).convert('RGB')
        thumb=ImageOps.contain(picture,(thumb_width-12,thumb_height-25))
        x=(i%4)*thumb_width+(thumb_width-thumb.width)//2;y=(i//4)*thumb_height+18
        contact.paste(thumb,(x,y));draw.text(((i%4)*thumb_width+8,(i//4)*thumb_height+3),f'Page {i+1}',fill='black')
    contact.save(PREVIEW/'contact.png')
    result={'date':'2026-12-02','main_pages':len(pdf.pages),'tables':sum(k.startswith('tab:') for k in labels),
            'figures':sum(k.startswith('fig:') for k in labels),'labels':labels,
            'all_table_and_figure_page_sequences_nondecreasing':True,
            'overfull_boxes':False,'undefined_references':False,'preview_folder':str(PREVIEW)}
    supp=PdfReader(REV/'supplement.pdf')
    supp_log=(REV/'supplement.log').read_text(encoding='utf-8',errors='replace')
    assert 'Overfull \\' not in supp_log and 'There were undefined references' not in supp_log
    result.update(supplement_pages=len(supp.pages),supplement_overfull_boxes=False,
                  supplement_undefined_references=False)
    supp_aux=(REV/'supplement.aux').read_text(encoding='utf-8')
    supp_labels={k:{'number':n,'page':int(p)} for k,n,p in re.findall(r'\\newlabel\{((?:tab|fig):[^}]+)\}\{\{([^}]+)\}\{(\d+)\}',supp_aux)}
    tables=sorted([v for k,v in supp_labels.items() if k.startswith('tab:')],key=lambda v:int(v['number'].lstrip('S')))
    assert [v['page'] for v in tables]==sorted(v['page'] for v in tables)
    result['supplement_labels']=supp_labels
    subprocess.run([str(POPPLER),'-scale-to','900','-png',str(REV/'supplement.pdf'),str(PREVIEW/'supplement')],check=True,capture_output=True)
    digits=len(str(len(supp.pages)))
    supp_images=[PREVIEW/f'supplement-{i:0{digits}d}.png' for i in range(1,len(supp.pages)+1)]
    sheet=Image.new('RGB',(4*thumb_width,((len(supp_images)+3)//4)*thumb_height),'#d7dde1')
    draw=ImageDraw.Draw(sheet)
    for i,path in enumerate(supp_images):
        thumb=ImageOps.contain(Image.open(path).convert('RGB'),(thumb_width-12,thumb_height-25))
        x=(i%4)*thumb_width+(thumb_width-thumb.width)//2;y=(i//4)*thumb_height+18
        sheet.paste(thumb,(x,y));draw.text(((i%4)*thumb_width+8,(i//4)*thumb_height+3),f'Supplement page {i+1}',fill='black')
    sheet.save(PREVIEW/'supplement_contact.png')
    (OUT/'checks.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))
