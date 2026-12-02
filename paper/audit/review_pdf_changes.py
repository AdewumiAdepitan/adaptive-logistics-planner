"""Check final PDF page counts/text and render pages containing the corrections."""
from pathlib import Path
import json
import logging
import subprocess
import sys
from pypdf import PdfReader

REV = Path(__file__).resolve().parents[1]
WORK = REV.parents[2]
RENDER = WORK / 'tmp/pdfs/equation_audit'
POPPLER = Path('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt/dependencies/native/poppler/Library/bin/pdftoppm.exe')

if __name__ == '__main__':
    logging.disable(50)
    RENDER.mkdir(parents=True, exist_ok=True)
    evidence = {}
    phase = sys.argv[1] if len(sys.argv)>1 else 'phase2'
    selections = [('main',['planning target','raw travel durations']),
                  ('supplement',['1200 seconds','minimum is the planning target'])]
    if phase == 'phase3':
        selections = [('main',['Comparator scope','Rescoring the six']),
                      ('supplement',['Checks on Experimental Choices'])]
    if phase == 'phase4':
        selections = [('main',['48 fresh']),
                      ('supplement',['Fresh Iteration-Budget Experiment'])]
    for name, phrases in selections:
        pdf = REV / (name + '.pdf')
        reader = PdfReader(pdf)
        pages = [' '.join(p.extract_text().split()) for p in reader.pages]
        matches = {phrase:[i+1 for i,t in enumerate(pages) if phrase in t] for phrase in phrases}
        assert all(matches.values()), matches
        rendered = []
        selected_pages = {p for hits in matches.values() for p in hits}
        if phase in {'phase3','phase4'} and name == 'supplement':
            selected_pages.update(range(min(selected_pages),len(pages)+1))
        if phase in {'phase3','phase4'} and name == 'main':
            selected_pages.update([len(pages)-1,len(pages)])
        if phase == 'phase4' and name == 'main':
            selected_pages.update([1,12])
        for page in sorted(selected_pages):
            output = RENDER / f'{phase}_{name}_page_{page}'
            subprocess.run([str(POPPLER),'-f',str(page),'-l',str(page),'-scale-to','1400',
                            '-png','-singlefile',str(pdf),str(output)],check=True,capture_output=True)
            rendered.append(str(output)+'.png')
        log = (REV / (name+'.log')).read_text(encoding='utf-8',errors='replace')
        evidence[name]={'pages':len(pages),'corrected_text_pages':matches,'rendered_pages':rendered,
                        'overfull_box': 'Overfull \\' in log,
                        'undefined_references': 'There were undefined references' in log}
    (REV/'audit'/phase/'pdf_checks.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    print(json.dumps(evidence,indent=2))
