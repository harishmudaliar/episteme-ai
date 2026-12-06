// @vitest-environment jsdom
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {AddPaperDialog,PaperInspector,PaperEvidence} from './PaperWorkflow';

afterEach(()=>{cleanup();vi.restoreAllMocks()});
beforeEach(()=>{HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','')};Element.prototype.scrollIntoView=vi.fn()});
const paper={id:'p1',entity_id:'paper-node',title:'Paper Alpha',authors:'A. Researcher',kind:'pdf',status:'ready',ingestion_progress:100,text_availability:'full_text'};
const citation={excerpt_id:'excerpt-1',source_id:'p1',title:paper.title,page:2,section:'',text:'Accuracy was 42 percent on the evaluation dataset.'};
const point={id:'point-1',title:'Reported accuracy',type:'finding',explanation:citation.text,citations:[citation],node_id:null};
const analysis={id:'analysis-1',status:'completed',provider:'demo',mode:'full_text',result:{summary:{text:'Extracted evidence.',citations:[citation]},findings:[],limitations:[],suggested_questions:[]},key_points:[point]};

function inspector(status='completed'){
  let saved=false;
  const req=vi.fn(async(path:string,init?:RequestInit)=>{
    if(path.endsWith('/sources/p1'))return {...paper,passages:[{id:'excerpt-1',page:2,text:citation.text}]};
    if(path.endsWith('/papers/p1/analysis'))return {availability:'full_text',analysis:{...analysis,status,error:status==='failed'?'Provider unavailable':'',key_points:[{...point,node_id:saved?'saved-node':null}]}};
    if(path.endsWith('/papers/p1/connections'))return [];
    if(path.endsWith('/chat/excerpts/excerpt-1'))return {...citation,text:'Exact full stored text on PDF page two.'};
    if(path.endsWith('/save')&&init?.method==='POST'){saved=true;return {node_id:'saved-node'}}
    return {};
  });
  const ask=vi.fn(),refresh=vi.fn();
  render(<PaperInspector wid="w1" source={paper} sources={[paper]} req={req} upload={vi.fn()} canEdit onClose={vi.fn()} onAsk={ask} onGraph={vi.fn()} onRefresh={refresh}/>);
  return {req,ask,refresh};
}

describe('Paper workflow',()=>{
  it('offers the existing duplicate paper instead of automatically adding/opening another node',async()=>{
    const added=vi.fn(),upload=vi.fn(async(_p,_f,progress)=>{progress(100);return {...paper,duplicate:true}});
    render(<AddPaperDialog wid="w1" req={vi.fn()} upload={upload} onAdded={added}/>);
    const file=new File(['%PDF-1.7 test'],'alpha.pdf',{type:'application/pdf'});
    fireEvent.drop(screen.getByText('Drop a PDF here or choose a file').closest('div')!,{dataTransfer:{files:[file]}});
    fireEvent.click(screen.getByRole('button',{name:'Add paper'}));
    expect(await screen.findByText(/This paper already exists/)).toBeTruthy();
    expect(added).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button',{name:'Open existing paper'}));expect(added).toHaveBeenCalledWith(expect.objectContaining({id:'p1'}));
  });

  it('shows Crossref metadata availability without claiming full text',async()=>{
    const req=vi.fn(async()=>({title:'Retrieved title',authors:'B. Author',year:'2024',url:'https://doi.org/10.1234/test',abstract:'',full_text_available:false}));
    render(<AddPaperDialog wid="w1" req={req} upload={vi.fn()} onAdded={vi.fn()}/>);
    fireEvent.click(screen.getByRole('button',{name:'DOI or link'}));
    fireEvent.change(screen.getByLabelText('DOI or paper link'),{target:{value:'10.1234/test'}});
    fireEvent.click(screen.getByRole('button',{name:'Look up DOI metadata'}));
    expect(await screen.findByText(/Metadata only.*Full text unavailable/)).toBeTruthy();
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('Retrieved title');
  });

  it('opens exact evidence, saves only a selected point, and passes the point to Research Chat',async()=>{
    const {req,ask,refresh}=inspector();
    await screen.findByText(/Completed · persisted analysis/);
    fireEvent.click(screen.getByRole('button',{name:'Key Points'}));
    const card=(await screen.findByRole('heading',{name:'Reported accuracy'})).closest('article')!;
    expect(req.mock.calls.some(([p])=>p.endsWith('/save'))).toBe(false);
    fireEvent.click(within(card).getByRole('button',{name:'View evidence'}));
    expect(await screen.findByText('Exact full stored text on PDF page two.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Close evidence'}));
    fireEvent.click(within(card).getByRole('button',{name:'Save to graph'}));
    await waitFor(()=>expect(refresh).toHaveBeenCalledOnce());
    fireEvent.click(screen.getByRole('button',{name:'Ask in Research Chat'}));
    expect(ask).toHaveBeenCalledWith(expect.objectContaining({id:'p1'}),expect.objectContaining({id:'point-1',citations:[citation]}));
  });

  it('shows failed analysis and retries the persisted paper without reuploading',async()=>{
    const {req}=inspector('failed');
    await screen.findByText('Provider unavailable');
    fireEvent.click(screen.getByRole('button',{name:'Retry analysis'}));
    await waitFor(()=>expect(req.mock.calls.some(([p,i])=>p.endsWith('/papers/p1/analyze')&&i?.method==='POST')).toBe(true));
    expect(req.mock.calls.some(([p,i])=>p.endsWith('/sources')&&i?.method==='POST')).toBe(false);
  });

  it('opens persisted edge evidence on demand',async()=>{
    const req=vi.fn(async()=>({...citation,text:'Stored connection evidence.'}));
    render(<PaperEvidence wid="w1" req={req} evidence={{explanation:'Human-confirmed relationship.',context:'Comparable setups require review.',citations:[citation]}}/>);
    expect(req).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'View supporting evidence'}));
    expect(await screen.findByText('Stored connection evidence.')).toBeTruthy();
  });
});
