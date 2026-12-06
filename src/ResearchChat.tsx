import {useEffect, useRef, useState, type ReactNode} from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import './research-chat.css';

type Request = (path:string, init?:RequestInit)=>Promise<any>;
type Settings = {id:string;title:string;scope:string;source_ids:string[];use_memory:boolean;archived:boolean;parent_id?:string;branch_message_id?:string};
type Message = {id:string;role:string;content:string;scope:string;source_ids:string[];status:string;error:string;provider:string;citations:any[];created_at:string};
const body=(method:string,value:any)=>({method,body:JSON.stringify(value)});

function Dialog({title,children,onClose}:{title:string;children:ReactNode;onClose:()=>void}){
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const prior=document.activeElement as HTMLElement;ref.current?.showModal();return()=>prior?.focus()},[]);
  return <dialog className="chat-dialog" ref={ref} onCancel={e=>{e.preventDefault();onClose()}}><header><h2>{title}</h2><button type="button" className="button outline small" onClick={onClose} aria-label="Close dialog">Close</button></header>{children}</dialog>;
}

export default function ResearchChat({wid,sources,entities,req,canEdit,initialSource,onGraphChange}:{wid:string;sources:any[];entities:any[];req:Request;canEdit:boolean;initialSource?:{id:string;nonce:number;prompt?:string;pointTitle?:string};onGraphChange:()=>void}){
  const base=`/workspaces/${wid}/chat`;
  const [history,setHistory]=useState<Settings[]>([]),[conversation,setConversation]=useState<Settings|null>(null),[messages,setMessages]=useState<Message[]>([]);
  const [question,setQuestion]=useState(''),[query,setQuery]=useState(''),[archived,setArchived]=useState(false),[historyOpen,setHistoryOpen]=useState(false);
  const [scope,setScope]=useState('general'),[selected,setSelected]=useState<string[]>(initialSource?[initialSource.id]:[]),[useMemory,setUseMemory]=useState(true);
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState(''),[citation,setCitation]=useState<any>(null);
  const [memories,setMemories]=useState<any[]>([]),[memoryOpen,setMemoryOpen]=useState(false),[memoryText,setMemoryText]=useState('');
  const [preview,setPreview]=useState<{kind:string;message?:Message;conversation?:Settings;text:string}|null>(null),[title,setTitle]=useState(''),[from,setFrom]=useState(''),[to,setTo]=useState(''),[relation,setRelation]=useState('related'),[dataset,setDataset]=useState('demo'),[datasets,setDatasets]=useState<any[]>([]);
  const [pendingSend,setPendingSend]=useState<{content:string;request_key:string;scope:string;source_ids:string[];use_memory:boolean}|null>(null);
  const activeId=useRef(''),bottom=useRef<HTMLDivElement>(null),sending=useRef(false);
  const historyPanel=useRef<HTMLElement>(null),historyToggle=useRef<HTMLButtonElement>(null);
  const generating=messages.find(m=>m.status==='generating');
  const historyLoad=async()=>{const rows=await req(`${base}/conversations?q=${encodeURIComponent(query)}&archived=${archived}`);setHistory(rows)};
  const load=async(id:string)=>{const row=await req(`${base}/conversations/${id}`);if(activeId.current!==id)return;setConversation(row);setMessages(row.messages);return row};
  const guarded=async(fn:()=>Promise<any>)=>{setError('');setBusy(true);try{await fn()}catch(e:any){setError(e.message)}finally{setBusy(false)}};
  const newChat=(source?:string)=>{activeId.current='';setConversation(null);setMessages([]);setQuestion('');setPendingSend(null);setScope(source?'selected':'general');setSelected(source?[source]:[]);setError('');setHistoryOpen(false)};
  useEffect(()=>{activeId.current='';setConversation(null);setMessages([]);setPendingSend(null);setUseMemory(true)},[wid]);
  useEffect(()=>{void historyLoad().catch(e=>setError(e.message))},[wid,query,archived]);
  useEffect(()=>{if(initialSource){newChat(initialSource.id);setQuestion(initialSource.prompt||'')}},[initialSource?.nonce]);
  useEffect(()=>{if(!conversation?.id)return;const id=conversation.id;const timer=setInterval(()=>{void load(id).catch(e=>setError(e.message))},1500);return()=>clearInterval(timer)},[conversation?.id,wid]);
  useEffect(()=>{bottom.current?.scrollIntoView({block:'nearest'})},[messages.length,generating?.status]);
  useEffect(()=>{if(historyOpen&&window.innerWidth<=640)historyPanel.current?.querySelector<HTMLButtonElement>('button')?.focus()},[historyOpen]);
  const open=async(id:string)=>{setPendingSend(null);activeId.current=id;const row=await load(id);if(row){setScope(row.scope);setSelected(row.source_ids);setUseMemory(row.use_memory);setQuestion('');setHistoryOpen(false)}};
  const saveSettings=async(row:Settings,changes:Partial<Settings>)=>req(`${base}/conversations/${row.id}`,body('PATCH',{...row,...changes}));
  const send=async(retry=false)=>{
    if(sending.current)return;sending.current=true;
    await guarded(async()=>{
      const request=retry&&pendingSend?pendingSend:{content:question,request_key:crypto.randomUUID(),scope,source_ids:selected,use_memory:useMemory};
      if(!request.content.trim())return;
      let row=conversation;
      if(!row){row=await req(`${base}/conversations`,body('POST',{scope:request.scope,source_ids:request.source_ids,use_memory:request.use_memory}));activeId.current=row!.id;setConversation(row)}
      setPendingSend(request);
      await req(`${base}/conversations/${row!.id}/messages`,body('POST',request));
      setPendingSend(null);setQuestion('');await load(row!.id);await historyLoad();
    });sending.current=false;
  };
  const control=async(m:Message,action:string)=>{await req(`${base}/conversations/${conversation!.id}/messages/${m.id}/${action}`,{method:'POST'});await load(conversation!.id)};
  const openExcerpt=async(id:string)=>{setCitation(await req(`${base}/excerpts/${id}`))};
  const showPreview=async(kind:string,m?:Message,row?:Settings,text?:string)=>{
    setPreview({kind,message:m,conversation:row,text:text??m?.content??''});setTitle(kind==='rename'?row!.title:'Research chat note');setFrom('');setTo('');setDataset('demo');
    if(kind==='experiment'){const catalog=await req(`/workspaces/${wid}/experiments/datasets`);setDatasets(catalog.datasets||[]);setTitle('Research question from chat')}
  };
  const confirm=async()=>{
    if(!preview)return;
    if(preview.kind==='delete'){await req(`${base}/conversations/${preview.conversation!.id}`,{method:'DELETE'});if(conversation?.id===preview.conversation!.id)newChat()}
    if(preview.kind==='rename'){const row=await saveSettings(preview.conversation!,{title});if(row.id===conversation?.id)setConversation(row)}
    if(preview.kind==='branch'){
      const row=await req(`${base}/conversations/${conversation!.id}/branch`,body('POST',{message_id:preview.message!.id,content:preview.text}));await open(row.id);
    }
    if(preview.kind==='remember'){await req(`${base}/memories`,body('POST',{content:preview.text,enabled:true}));setNotice('Saved privately in this workspace.')}
    if(preview.kind==='note'){
      const references=(preview.message?.citations||[]).map(c=>`${c.title}, page ${c.page} (stored excerpt ${c.excerpt_id})`).join('\n');
      await req(`/workspaces/${wid}/entities`,body('POST',{type:'note',title,content:preview.text+(references?`\n\nReferences:\n${references}`:'')}));onGraphChange();setNotice('Graph note saved.')
    }
    if(preview.kind==='relationship'){
      await req(`/workspaces/${wid}/edges`,body('POST',{source_id:from,target_id:to,relation}));onGraphChange();setNotice('Confirmed relationship saved.')
    }
    if(preview.kind==='experiment'){
      const node=await req(`/workspaces/${wid}/entities`,body('POST',{type:'question',title,content:preview.text}));
      try{await req(`/workspaces/${wid}/experiments/plans/propose`,body('POST',{question_id:node.id,dataset_mode:dataset==='demo'?'demo':'csv_version',dataset_version_id:dataset==='demo'?null:dataset}));setNotice('Experiment draft created. Open Runs to review and approve before execution.')}
      catch(e:any){throw new Error(`Question saved to the graph; plan creation failed: ${e.message}. Open Runs to propose a plan for that question.`)}finally{onGraphChange()}
    }
    setPreview(null);await historyLoad();
  };
  const updateMemory=async(m:any,changes:any)=>{await req(`${base}/memories/${m.id}`,body('PATCH',{...m,...changes}));setMemories(await req(`${base}/memories`))};
  return <section className="research-chat" aria-label="Research chat">
    <div className="chat-toolbar"><button ref={historyToggle} className="button outline small chat-history-toggle" aria-expanded={historyOpen} onClick={()=>setHistoryOpen(!historyOpen)}>Chat history</button><button className="button outline small" onClick={()=>void guarded(async()=>{setMemories(await req(`${base}/memories`));setMemoryOpen(true)})}>Workspace memories</button></div>
    {error&&<div className="form-error" role="alert">{error}{pendingSend&&<button className="button outline small" disabled={busy} onClick={()=>void send(true)}>Retry send</button>}</div>}
    {notice&&<div className="chat-notice" role="status">{notice}<button className="button text small" onClick={()=>setNotice('')}>Dismiss</button></div>}
    <div className="chat-columns">
      <aside ref={historyPanel} className={`chat-history ${historyOpen?'is-open':''}`} aria-label="Conversation history" onKeyDown={e=>{if(!historyOpen||window.innerWidth>640)return;if(e.key==='Escape'){setHistoryOpen(false);historyToggle.current?.focus()}if(e.key==='Tab'){const items=Array.from(historyPanel.current?.querySelectorAll<HTMLElement>('button,input')||[]);const first=items[0],last=items[items.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}}}}><button className="button outline small chat-history-toggle" onClick={()=>{setHistoryOpen(false);historyToggle.current?.focus()}}>Close history</button><button className="button primary" onClick={()=>newChat()}>New chat</button><label>Search history<input aria-label="Search chat history" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Title or message text"/></label><label><input type="checkbox" checked={archived} onChange={e=>setArchived(e.target.checked)}/> Show archived</label>
        {history.map(row=><article key={row.id} className={row.id===conversation?.id?'chat-history-active':''}><button className="chat-title" onClick={()=>void guarded(()=>open(row.id))}>{row.title}</button><div className="chat-history-actions"><button onClick={()=>void guarded(()=>showPreview('rename',undefined,row))}>Rename</button><button onClick={()=>void guarded(async()=>{const updated=await saveSettings(row,{archived:!row.archived});if(conversation?.id===row.id)setConversation(updated);await historyLoad()})}>{row.archived?'Restore':'Archive'}</button><button onClick={()=>void guarded(()=>showPreview('delete',undefined,row))}>Delete</button></div></article>)}
        {!history.length&&<p className="muted">No conversations found.</p>}
      </aside>
      <div className="chat-thread">
        <header className="chat-thread-heading"><h2>{conversation?.title||'Ask a research question'}</h2>{conversation?.parent_id&&<p>Branch from an edited question. <button className="button text small" onClick={()=>void guarded(()=>open(conversation.parent_id!))}>Open original conversation</button></p>}{conversation?.archived&&<p>Archived conversation</p>}</header>
        <div className="chat-messages" aria-label="Messages" aria-busy={!!generating}>
          {!messages.length&&<div className="chat-welcome"><h3>Build understanding from your sources</h3><p>Select one or more papers to summarize methods, compare findings, or explore limitations. Choose General conversation for questions beyond your sources.</p><div>{['Summarize the main claims and limitations','Explain its method more simply','Compare these papers','Draft a literature review outline'].map(text=><button key={text} className="button outline small" onClick={()=>setQuestion(text)}>{text}</button>)}</div></div>}
          {messages.map(m=><article className={`chat-message chat-${m.role}`} key={m.id}><header><b>{m.role==='user'?'You':'Research assistant'}</b><small>{m.role==='assistant'?(m.provider==='demo'?'Demo fixture · ':'')+(m.scope==='general'?'General conversation':'Source-grounded'):'Question'} · {new Date(m.created_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</small></header>
            <div className="chat-markdown"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{img:({alt})=><span>[Image unavailable: {alt}]</span>,a:({href,children})=>href?.startsWith('#excerpt-')?<button className="chat-inline-citation" onClick={()=>void guarded(()=>openExcerpt(href.slice(9)))}>{children}</button>:<a href={href} target="_blank" rel="noreferrer">{children}</a>}}>{m.content.replace(/\[([0-9a-f-]{36})\]/g,(match,id)=>{const i=m.citations.findIndex(c=>c.excerpt_id===id);return i<0?match:`[${i+1}](#excerpt-${id})`})}</ReactMarkdown></div>
            {m.status!=='complete'&&<p role="status" className={`chat-state chat-state-${m.status}`}>{m.status==='generating'?'Preparing reply…':m.status==='stopped'?'Stopped. This reply was not completed.':`Failed: ${m.error}`}</p>}
            {m.citations.length>0&&<div className="chat-citations" aria-label="Citations">{m.citations.map((c:any,i:number)=><button className="button outline small" key={c.excerpt_id} onClick={()=>void guarded(()=>openExcerpt(c.excerpt_id))}>[{i+1}] {c.title} · p. {c.page}</button>)}</div>}
            <footer className="chat-message-actions">
              {m.content&&<button onClick={()=>void guarded(async()=>{await navigator.clipboard.writeText(m.content);setNotice('Copied message.')})}>Copy</button>}
              {m.role==='user'&&<button disabled={!!generating||busy} onClick={()=>void guarded(()=>showPreview('branch',m))}>Edit in new branch</button>}
              {m.role==='assistant'&&m.status!=='generating'&&<button disabled={!!generating||busy} onClick={()=>void guarded(()=>control(m,'retry'))}>{m.status==='complete'?'Regenerate':'Retry reply'}</button>}
              {m.status==='complete'&&m.content&&<button onClick={()=>void guarded(()=>showPreview('remember',m))}>Remember in this workspace</button>}
              {m.role==='assistant'&&m.status==='complete'&&canEdit&&<><button onClick={()=>void guarded(()=>showPreview('note',m))}>Save graph note…</button><button onClick={()=>void guarded(()=>showPreview('relationship',m))}>Propose relationship…</button><button onClick={()=>void guarded(()=>showPreview('experiment',m))}>Draft experiment…</button></>}
            </footer>
          </article>)}<div ref={bottom}/>
        </div>
        <form className="chat-composer" onSubmit={e=>{e.preventDefault();void send()}}>
          <div className="chat-scope"><label>Answer scope<select aria-label="Answer scope" disabled={!!generating} value={scope} onChange={e=>setScope(e.target.value)}><option value="general">General conversation</option><option value="selected">Selected sources</option><option value="workspace">Workspace-wide evidence</option></select></label><label><input type="checkbox" checked={useMemory} disabled={!!generating} onChange={e=>{setUseMemory(e.target.checked);if(conversation)void guarded(async()=>{const row=await saveSettings(conversation,{use_memory:e.target.checked});setConversation(row)})}}/> Use saved memories</label></div>
          {scope==='selected'&&<details open className="chat-source-selection"><summary>Attached papers ({selected.length})</summary><div>{sources.map(s=><label key={s.id}><input type="checkbox" disabled={!!generating} checked={selected.includes(s.id)} onChange={e=>setSelected(e.target.checked?[...selected,s.id]:selected.filter(id=>id!==s.id))}/><span>{s.title}<small>{s.status==='ready'?'Attached · extracted evidence available':`${s.status} · evidence not ready`}</small></span></label>)}</div>{!sources.length&&<p>Add a paper from Sources first.</p>}</details>}
          {initialSource?.pointTitle&&<p className="chat-point-context">Key point: {initialSource.pointTitle}</p>}<div className="chat-active-scope" role="status">{scope==='selected'?`Selected: ${selected.map(id=>sources.find(s=>s.id===id)?.title||'Unavailable source').join(', ')||'Choose a paper'}`:scope==='workspace'?'Workspace-wide · all authorized ready sources':'General conversation · uses model knowledge'}{!useMemory?' · Saved memories disabled':''}</div>
          <label className="sr-only" htmlFor="research-question">Research question</label><textarea id="research-question" placeholder="Ask about claims, methods, results, or your next experiment…" rows={3} maxLength={16000} value={question} onChange={e=>setQuestion(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();if(!generating&&!busy)void send()}}}/>
          <div className="chat-send-row"><small>Ctrl / ⌘ + Enter to send · Graph edits require confirmation</small>{generating?<button type="button" className="button outline" disabled={busy} onClick={()=>void guarded(()=>control(generating,'stop'))}>Stop</button>:<button className="button primary" disabled={busy||!question.trim()||(scope==='selected'&&!selected.length)}>{busy?'Saving…':'Send'}</button>}</div>
        </form>
      </div>
    </div>
    {citation&&<Dialog title={`${citation.title} · page ${citation.page}`} onClose={()=>setCitation(null)}><small>Exact stored excerpt · {citation.excerpt_id}</small><p className="chat-excerpt">{citation.text}</p>{canEdit&&<button className="button outline" onClick={()=>{const text=`${citation.title}, page ${citation.page} (stored excerpt ${citation.excerpt_id})\n\n${citation.text}`;setCitation(null);void guarded(()=>showPreview('note',undefined,undefined,text))}}>Save excerpt as graph note…</button>}</Dialog>}
    {preview&&<Dialog title={preview.kind==='delete'?'Permanently delete conversation?':preview.kind==='branch'?'Edit question in a new branch':preview.kind==='remember'?'Remember in this workspace':preview.kind==='rename'?'Rename conversation':`Preview ${preview.kind}`} onClose={()=>setPreview(null)}>
      <form onSubmit={e=>{e.preventDefault();void guarded(confirm)}} className="chat-preview">
        {preview.kind==='delete'?<p>Delete “{preview.conversation!.title}” and all its messages and summaries permanently? Saved memories and independently created branches remain separate.</p>:<>
          {['note','experiment','rename'].includes(preview.kind)&&<label>Title<input autoFocus required maxLength={preview.kind==='rename'?180:500} value={title} onChange={e=>setTitle(e.target.value)}/></label>}
          {preview.kind!=='rename'&&<label>{preview.kind==='remember'?'Saved context (private to you in this workspace)':'Review content'}<textarea rows={8} required maxLength={preview.kind==='remember'?4000:16000} value={preview.text} onChange={e=>setPreview({...preview,text:e.target.value})}/></label>}
          {preview.kind==='branch'&&<p>The original conversation is preserved. Earlier turns are copied into a clearly marked branch.</p>}
          {preview.kind==='relationship'&&<><label>From<select required value={from} onChange={e=>setFrom(e.target.value)}><option value="">Choose graph node</option>{entities.map(n=><option key={n.id} value={n.id}>{n.title}</option>)}</select></label><label>To<select required value={to} onChange={e=>setTo(e.target.value)}><option value="">Choose graph node</option>{entities.filter(n=>n.id!==from).map(n=><option key={n.id} value={n.id}>{n.title}</option>)}</select></label><label>Relationship<select value={relation} onChange={e=>setRelation(e.target.value)}>{['related','supports','contradicts','uses','cites','grounded_by','derived_from'].map(r=><option key={r}>{r}</option>)}</select></label><p>Confirming adds this relationship to the graph.</p></>}
          {preview.kind==='experiment'&&<><label>Dataset<select value={dataset} onChange={e=>setDataset(e.target.value)}><option value="demo">Demo dataset</option>{datasets.filter(d=>d.mode==='csv_version').map(d=><option key={d.id} value={d.id}>{d.title} · v{d.version}</option>)}</select></label><p>Creates a question node and a clustering plan draft using the existing supported template. Review configuration and approve in Runs before any job can execute.</p></>}
        </>}
        <button className="button primary" disabled={busy}>{busy?'Saving…':preview.kind==='delete'?'Delete permanently':preview.kind==='branch'?'Create branch and send':'Confirm'}</button>
        {error&&<p className="form-error" role="alert">{error}</p>}
      </form>
    </Dialog>}
    {memoryOpen&&<Dialog title="Private workspace memories" onClose={()=>setMemoryOpen(false)}><p>Only explicitly saved context is used in new chats. Turn off “Use saved memories” before starting a chat to omit it.</p><form className="chat-preview" onSubmit={e=>{e.preventDefault();void guarded(async()=>{await req(`${base}/memories`,body('POST',{content:memoryText,enabled:true}));setMemoryText('');setMemories(await req(`${base}/memories`))})}}><label>New memory<textarea required maxLength={4000} value={memoryText} onChange={e=>setMemoryText(e.target.value)}/></label><button className="button primary" disabled={busy}>Remember in this workspace</button></form>{memories.map(m=><div className="chat-memory" key={m.id}><textarea aria-label="Edit saved memory" maxLength={4000} value={m.content} onChange={e=>setMemories(memories.map(item=>item.id===m.id?{...item,content:e.target.value}:item))}/><label><input type="checkbox" checked={m.enabled} onChange={e=>void guarded(()=>updateMemory(m,{enabled:e.target.checked}))}/> Enabled</label><button className="button outline small" disabled={busy||!m.content.trim()} onClick={()=>void guarded(()=>updateMemory(m,{}))}>Save edit</button><button className="button outline small" disabled={busy} onClick={()=>void guarded(async()=>{await req(`${base}/memories/${m.id}`,{method:'DELETE'});setMemories(await req(`${base}/memories`))})}>Delete memory</button></div>)}{error&&<p className="form-error" role="alert">{error}</p>}</Dialog>}
  </section>;
}
