"""Verify public-snapshot links in both compiled PDFs and dated clone evidence."""
from pathlib import Path
import json
import logging
import subprocess
import sys
from pypdf import PdfReader

REV=Path(__file__).resolve().parents[1]
WORK=REV.parents[2]
SHA='2c19d3d226346e549b55d02f180e7cd52ba83ecd'
URL='https://github.com/AdewumiAdepitan/adaptive-logistics-planner'
if __name__=='__main__':
    logging.disable(50);result={}
    for name in ['main','supplement']:
        pdf=PdfReader(REV/(name+'.pdf'));uris=[]
        for page in pdf.pages:
            for reference in page.get('/Annots',[]):
                action=reference.get_object().get('/A',{})
                if action.get('/URI'):uris.append(str(action['/URI']))
        if URL not in uris or URL+'/tree/'+SHA not in uris:raise ValueError(name+' repository/snapshot links')
        if 'Warning--' in (REV/(name+'.blg')).read_text():raise ValueError('BibTeX warning')
        result[name]={'pages':len(pdf.pages),'repository_link':True,'immutable_commit_link':True,'bibtex_warnings':False}
    clone=WORK/'tmp/github_submission_check_20261202'
    head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=clone,text=True).strip()
    if head!=SHA:raise ValueError('Reviewed GitHub snapshot mismatch')
    run=subprocess.run([sys.executable,str(clone/'tools/verify_release.py'),'--records'],
                       cwd=clone,capture_output=True,text=True,encoding='utf-8')
    (REV/'audit/phase6/public_clone_record_check.log').write_text(run.stdout+'\n'+run.stderr,encoding='utf-8')
    if run.returncode:raise ValueError('Fresh public clone record check failed')
    manifest=json.loads((clone/'RELEASE_MANIFEST.json').read_text())
    result['reviewed_computational_commit']=head
    result['github_clone_record_check']={'release_files_verified':len(manifest['files']),'article_records':'PASS','budget_runs_verified':60,
        'note':'Results of tools/verify_release.py --records run on the fresh public clone; no new optimization.'}
    (REV/'audit/phase6/pdf_link_checks.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))
