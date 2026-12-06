// @vitest-environment jsdom
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import ResearchChat from './ResearchChat';

const source={id:'paper-1',title:'Paired permutation methods',status:'ready'};
const conversation={id:'chat-1',title:'Methods chat',scope:'selected',source_ids:['paper-1'],use_memory:true,archived:false};
const question={id:'q1',role:'user',content:'Explain the method',scope:'selected',source_ids:['paper-1'],citations:[],status:'complete',created_at:'2026-11-27T10:00:00Z'};
const answer={...question,id:'a1',role:'assistant',provider:'demo',content:'A method summary [00000000-0000-0000-0000-000000000001]',citations:[{excerpt_id:'00000000-0000-0000-0000-000000000001',source_id:'paper-1',title:source.title,page:2,text:'Stored method evidence.'}]};

function setup(extra?:(path:string,init?:RequestInit)=>any){
  const req=vi.fn(async(path:string,init?:RequestInit)=>{
    const result=extra?.(path,init);if(result!==undefined)return result;
    if(path.includes('/excerpts/'))return {...answer.citations[0],text:'Exact stored excerpt on page two.'};
    if(path.endsWith('/experiments/datasets'))return {datasets:[]};
    if(path.endsWith('/memories'))return [];
    if(path.includes('/conversations?'))return [conversation];
    if(path.endsWith('/conversations/chat-1')&&!init)return {...conversation,messages:[question,answer]};
    if(path.endsWith('/conversations')&&init?.method==='POST')return conversation;
    return {};
  });
  const graph=vi.fn();render(<ResearchChat wid="ws1" sources={[source]} entities={[{id:'n1',title:'Question'}]} req={req} canEdit onGraphChange={graph}/>);
  return {req,graph};
}

beforeEach(()=>{
  Element.prototype.scrollIntoView=vi.fn();
  HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','')};
});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

describe('Research chat',()=>{
  it('keeps mobile history keyboard focus inside the drawer and restores its trigger',async()=>{
    const width=window.innerWidth;Object.defineProperty(window,'innerWidth',{value:390,configurable:true});
    setup();await screen.findByRole('button',{name:'Methods chat'});
    const trigger=screen.getByRole('button',{name:'Chat history'});fireEvent.click(trigger);
    const close=screen.getByRole('button',{name:'Close history'});
    await waitFor(()=>expect(document.activeElement).toBe(close));
    fireEvent.keyDown(close,{key:'Tab',shiftKey:true});
    expect(document.activeElement).toBe(screen.getByRole('button',{name:'Delete'}));
    fireEvent.keyDown(document.activeElement!,{key:'Escape'});
    expect(document.activeElement).toBe(trigger);expect(trigger.getAttribute('aria-expanded')).toBe('false');
    Object.defineProperty(window,'innerWidth',{value:width,configurable:true});
  });
  it('opens persisted history and exact citations with a graph preview before mutation',async()=>{
    const {req,graph}=setup();fireEvent.click(await screen.findByRole('button',{name:'Methods chat'}));
    fireEvent.click(await screen.findByRole('button',{name:'1'}));
    expect(await screen.findByText('Exact stored excerpt on page two.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Save excerpt as graph note…'}));
    expect(await screen.findByRole('heading',{name:'Preview note'})).toBeTruthy();
    expect(req.mock.calls.some(([p,i])=>p.endsWith('/entities')&&i?.method==='POST')).toBe(false);
    fireEvent.click(screen.getByRole('button',{name:'Confirm'}));
    await waitFor(()=>expect(graph).toHaveBeenCalledOnce());
    const mutation=req.mock.calls.find(([p,i])=>p.endsWith('/entities')&&i?.method==='POST');
    expect(JSON.parse(String(mutation![1]!.body)).content).toContain('Exact stored excerpt on page two.');
    expect(JSON.parse(String(mutation![1]!.body)).content).toContain('page 2 (stored excerpt');
  });

  it('requires permanent deletion confirmation and preserves data on cancel',async()=>{
    const {req}=setup();fireEvent.click(await screen.findByRole('button',{name:'Delete'}));
    expect(await screen.findByRole('heading',{name:'Permanently delete conversation?'})).toBeTruthy();
    expect(req.mock.calls.some(([,i])=>i?.method==='DELETE')).toBe(false);
    fireEvent.click(screen.getByRole('button',{name:'Close dialog'}));
    expect(req.mock.calls.some(([,i])=>i?.method==='DELETE')).toBe(false);
  });

  it('retries an interrupted send with the same idempotency key',async()=>{
    let sends=0;
    const {req}=setup((p,i)=>{
      if(p.endsWith('/messages')&&i?.method==='POST'){sends++;if(sends===1)throw new Error('Connection interrupted');return {id:'a1'}}
    });
    fireEvent.change(screen.getByLabelText('Research question'),{target:{value:'Hello'}});
    fireEvent.click(screen.getByRole('button',{name:'Send'}));
    fireEvent.click(await screen.findByRole('button',{name:'Retry send'}));
    await waitFor(()=>expect(sends).toBe(2));
    const calls=req.mock.calls.filter(([p])=>p.endsWith('/messages'));
    expect(JSON.parse(String(calls[0][1]!.body)).request_key).toBe(JSON.parse(String(calls[1][1]!.body)).request_key);
  });

  it('sends an explicit paper scope and allows new chat memory opt-out',async()=>{
    const {req}=setup();fireEvent.change(screen.getByLabelText('Answer scope'),{target:{value:'selected'}});
    fireEvent.click(screen.getByLabelText(/Paired permutation methods/));
    fireEvent.click(screen.getByLabelText('Use saved memories'));
    fireEvent.change(screen.getByLabelText('Research question'),{target:{value:'Summarize this paper'}});
    fireEvent.click(screen.getByRole('button',{name:'Send'}));
    await waitFor(()=>expect(req.mock.calls.some(([p])=>p.endsWith('/messages'))).toBe(true));
    const call=req.mock.calls.find(([p])=>p.endsWith('/messages'));
    expect(JSON.parse(String(call![1]!.body))).toMatchObject({scope:'selected',source_ids:['paper-1'],use_memory:false});
  });

  it('creates an experiment draft only after preview confirmation and never approves it',async()=>{
    const {req}=setup((p,i)=>p.endsWith('/entities')&&i?.method==='POST'?{id:'new-question'}:undefined);
    fireEvent.click(await screen.findByRole('button',{name:'Methods chat'}));
    fireEvent.click(await screen.findByRole('button',{name:'Draft experiment…'}));
    expect(await screen.findByRole('heading',{name:'Preview experiment'})).toBeTruthy();
    expect(req.mock.calls.some(([p])=>p.endsWith('/plans/propose'))).toBe(false);
    fireEvent.click(screen.getByRole('button',{name:'Confirm'}));
    await screen.findByText(/Experiment draft created/);
    expect(req.mock.calls.some(([p])=>p.endsWith('/plans/propose'))).toBe(true);
    expect(req.mock.calls.some(([p])=>p.endsWith('/decision'))).toBe(false);
  });
});
