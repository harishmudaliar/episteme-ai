// @vitest-environment jsdom
import { afterEach,beforeEach,describe,expect,it,vi } from 'vitest';
import { cleanup,fireEvent,render,screen,waitFor,within } from '@testing-library/react';
import App from './App';

afterEach(()=>{cleanup();vi.restoreAllMocks();window.history.replaceState({},'', '/')});
beforeEach(()=>vi.stubGlobal('ResizeObserver',class {observe(){} unobserve(){} disconnect(){}}));
const response=(body:any,status=200)=>new Response(status===204?null:JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}});
const user={id:'u-1',name:'Ada Researcher',email:'ada@example.org'};
const workspace={id:'ws-1',name:'Secure study',role:'owner'};
const noSession=(url:string)=>url.endsWith('/auth/session')?response({detail:'Sign in required'},401):response({});

describe('authentication and protected routes',()=>{
  it('redirects the legacy /login path to /sign-in',async()=>{
    window.history.replaceState({},'','/login');vi.stubGlobal('fetch',vi.fn(async(input:any)=>noSession(String(input))));render(<App/>);
    expect(await screen.findByRole('heading',{name:'Sign in to your workspace'})).toBeTruthy();
    expect(window.location.pathname).toBe('/sign-in');
  });
  it('redirects direct protected-route access to sign-in with the internal destination',async()=>{
    window.history.replaceState({},'','/workspace/ws-1?tab=graph');
    vi.stubGlobal('fetch',vi.fn(async(input:any)=>noSession(String(input))));
    render(<App/>);
    expect(await screen.findByRole('heading',{name:'Sign in to your workspace'})).toBeTruthy();
    expect(window.location.pathname).toBe('/sign-in');
    expect(new URLSearchParams(window.location.search).get('next')).toBe('/workspace/ws-1?tab=graph');
  });

  it('uses an existing cookie session on reload and restores the requested workspace',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    vi.stubGlobal('fetch',vi.fn(async(input:any)=>{
      const url=String(input);
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-1'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities')||url.endsWith('/activity')||url.endsWith('/edges')||url.endsWith('/memory'))return response([]);
      return response({});
    }));
    render(<App/>);
    expect(await screen.findByRole('heading',{name:'Graph'})).toBeTruthy();
    expect((await screen.findAllByText('Secure study')).length).toBeGreaterThan(0);
  });

  it('shows sign-up field errors, reveals passwords, and guides successful registration to sign-in',async()=>{
    const fetchMock=vi.fn(async(input:any,init:any)=>{
      if(String(input).endsWith('/auth/session'))return response({detail:'Sign in required'},401);
      if(String(input).endsWith('/auth/signup'))return response({message:'Account created. Please sign in.',user},201);
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);window.history.replaceState({},'','/sign-up');render(<App/>);
    await screen.findByRole('heading',{name:'Create your account'});
    fireEvent.change(screen.getByLabelText('Name'),{target:{value:'Ada'}});
    fireEvent.change(screen.getByLabelText('Email'),{target:{value:'ada@example.org'}});
    fireEvent.change(screen.getByLabelText('Password'),{target:{value:'ResearchPass!9'}});
    fireEvent.change(screen.getByLabelText('Confirm password'),{target:{value:'DifferentPass!9'}});
    fireEvent.click(screen.getByRole('button',{name:'Create account'}));
    expect(await screen.findByText('Passwords do not match.')).toBeTruthy();
    expect(screen.getByLabelText('Confirm password').getAttribute('aria-invalid')).toBe('true');
    expect(screen.getByLabelText('Confirm password').getAttribute('aria-describedby')).toBe('confirm-password-error');
    expect(screen.getByRole('alert').textContent).toBe('Passwords do not match.');
    fireEvent.click(screen.getByRole('button',{name:'Show password'}));
    expect((screen.getByLabelText('Password') as HTMLInputElement).type).toBe('text');
    fireEvent.change(screen.getByLabelText('Confirm password'),{target:{value:'ResearchPass!9'}});
    fireEvent.click(screen.getByRole('button',{name:'Create account'}));
    expect(await screen.findByRole('heading',{name:'Sign in to your workspace'})).toBeTruthy();
    expect(await screen.findByText('Account created. Please sign in.')).toBeTruthy();
    expect(window.location.pathname).toBe('/sign-in');
    expect((screen.getByLabelText('Password') as HTMLInputElement).value).toBe('');
    expect((screen.getByLabelText('Password') as HTMLInputElement).type).toBe('password');
  });

  it('signs in to an allowed requested route and signs out from the account menu',async()=>{
    window.history.replaceState({},'','/sign-in?next=%2Fworkspace%2Fws-1');
    const fetchMock=vi.fn(async(input:any,init:any)=>{
      const url=String(input),method=init?.method||'GET';
      if(url.endsWith('/auth/session'))return response({detail:'Sign in required'},401);
      if(url.endsWith('/auth/signin'))return response({user,csrf_token:'csrf-2'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities')||url.endsWith('/activity')||url.endsWith('/edges')||url.endsWith('/memory'))return response([]);
      if(url.endsWith('/auth/signout')&&method==='POST')return response(null,204);
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Sign in to your workspace'});
    fireEvent.change(screen.getByLabelText('Email'),{target:{value:'ada@example.org'}});
    fireEvent.change(screen.getByLabelText('Password'),{target:{value:'ResearchPass!9'}});
    fireEvent.click(screen.getByRole('button',{name:'Sign in'}));
    expect(await screen.findByRole('heading',{name:'Graph'})).toBeTruthy();
    expect(window.location.pathname).toBe('/workspace/ws-1');
    fireEvent.click(screen.getByRole('button',{name:'Account menu'}));
    fireEvent.click(await screen.findByRole('button',{name:'Sign out'}));
    await waitFor(()=>expect(window.location.pathname).toBe('/sign-in'));
    expect(fetchMock.mock.calls.some(([url])=>String(url).endsWith('/auth/signout'))).toBe(true);
  });

  it('falls back to the workspace picker for a non-allowed sign-in destination',async()=>{
    window.history.replaceState({},'','/sign-in?next=https%3A%2F%2Fevil.example%2F');
    vi.stubGlobal('fetch',vi.fn(async(input:any)=>{
      const url=String(input);
      if(url.endsWith('/auth/session'))return response({detail:'Sign in required'},401);
      if(url.endsWith('/auth/signin'))return response({user,csrf_token:'csrf-3'});
      if(url.endsWith('/workspaces'))return response([]);
      return response({});
    }));render(<App/>);
    await screen.findByRole('heading',{name:'Sign in to your workspace'});
    fireEvent.change(screen.getByLabelText('Email'),{target:{value:'ada@example.org'}});
    fireEvent.change(screen.getByLabelText('Password'),{target:{value:'ResearchPass!9'}});
    fireEvent.click(screen.getByRole('button',{name:'Sign in'}));
    expect(await screen.findByRole('heading',{name:'Choose a workspace'})).toBeTruthy();
    expect(window.location.origin).toBe('http://localhost:3000');
    expect(window.location.pathname).toBe('/workspaces');
  });

  it('redirects an expired active session back to sign-in',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');let entityCalls=0;
    vi.stubGlobal('fetch',vi.fn(async(input:any)=>{
      const url=String(input);
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-old'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities')){entityCalls++;return response({detail:'Session expired'},401)}
      return response([]);
    }));render(<App/>);
    expect(await screen.findByRole('heading',{name:'Sign in to your workspace'})).toBeTruthy();
    expect(entityCalls).toBeGreaterThan(0);
    expect(new URLSearchParams(window.location.search).get('next')).toBe('/workspace/ws-1');
  });
});

describe('report export and public share',()=>{
  it('previews selected fields and issues a link only after snapshot review',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    let previewCount=0;
    const markdown='# Saved research report\n\nRun ID: run-1\n';
    const fetchMock=vi.fn(async(input:any,init:any={})=>{
      const url=String(input),method=init.method||'GET';
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-report'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/reports/snapshots')&&method==='GET')return response([]);
      if(url.endsWith('/reports/snapshots/preview')&&method==='POST'){
        previewCount++;
        return response({id:`snapshot-${previewCount}`,title:'Secure study — Research report',markdown});
      }
      if(url.endsWith('/reports/snapshots/snapshot-2/publish')&&method==='POST')return response({id:'snapshot-2',state:'published',token:'unguessable-token-syntheticabcdefghijklmnopqrstuvwxy'});
      if(url.endsWith('/reports/snapshots/preview')&&method==='POST')return response({id:'snapshot',markdown});
      if(url.includes('/reports/snapshots/')&&url.endsWith('/publish')&&method==='POST')return response({id:'snapshot-2',state:'published',token:'unguessable-token-syntheticabcdefghijklmnopqrstuvwxy'});
      if(url.endsWith('/entities')||url.endsWith('/activity')||url.endsWith('/edges')||url.endsWith('/memory')||url.endsWith('/sources')||url.endsWith('/agents/reviews')||url.endsWith('/proposals')||url.endsWith('/graph-views')||url.endsWith('/experiments/plans')||url.endsWith('/experiments/runs'))return response([]);
      if(url.endsWith('/agents/provider'))return response({provider:'demo',label:'Demo provider',ready:true});
      if(url.endsWith('/experiments/template'))return response({});
      if(url.endsWith('/experiments/datasets'))return response({datasets:[]});
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    fireEvent.click(screen.getByRole('button',{name:'Export Markdown report'}));
    expect(await screen.findByRole('heading',{name:'Export research report'})).toBeTruthy();
    const notes=screen.getByLabelText('Researcher notes') as HTMLInputElement;
    expect(notes.checked).toBe(false);
    fireEvent.click(notes);
    fireEvent.click(screen.getByRole('button',{name:'Generate server preview'}));
    expect(await screen.findByText('Exact snapshot preview')).toBeTruthy();
    expect(fetchMock.mock.calls.some(([url,init])=>String(url).endsWith('/reports/snapshots/preview')&&JSON.parse((init as any).body).include_notes===true)).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:'Share a snapshot'}));
    expect(await screen.findByRole('heading',{name:'Share a report snapshot'})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Generate server preview'}));
    expect(await screen.findByText('Exact snapshot preview')).toBeTruthy();
    const review=screen.getByLabelText(/I reviewed this exact snapshot/);
    fireEvent.click(review);
    fireEvent.click(screen.getByRole('button',{name:'Issue read-only link'}));
    expect(await screen.findByRole('textbox',{name:'Read-only share URL'})).toBeTruthy();
    expect((screen.getByRole('textbox',{name:'Read-only share URL'}) as HTMLInputElement).value).toContain('/share/unguessable-token-');
    expect(fetchMock.mock.calls.some(([url,init])=>String(url).endsWith('/reports/snapshots/snapshot-2/publish')&&(init as any)?.method==='POST')).toBe(true);
  });

  it('opens a signed-out shared report only through the public snapshot endpoint',async()=>{
    const token='shareToken_syntheticabcdefghijklmnopqrstuvwxy';
    window.history.replaceState({},'','/share/'+token);
    const fetchMock=vi.fn(async(input:any,init:any={})=>{
      const url=String(input);
      if(url.endsWith('/auth/session'))return response({detail:'Sign in required'},401);
      if(url.endsWith(`/shared/${token}`))return response({title:'Published snapshot',markdown:'# Public result\n\nSilhouette: 0.81\n'});
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    expect(await screen.findByRole('heading',{name:'Published snapshot'})).toBeTruthy();
    expect(screen.getByText(/Silhouette: 0.81/)).toBeTruthy();
    const sharedCall=fetchMock.mock.calls.find(([url])=>String(url).endsWith(`/shared/${token}`));
    expect(sharedCall?.[1]?.credentials).toBe('omit');
    expect(fetchMock.mock.calls.some(([url])=>String(url).includes('/workspaces'))).toBe(false);
  });

  it('shows a useful state when a public share link was revoked',async()=>{
    const token='revokedToken_syntheticabcdefghijklmnopqrstuvwxy';
    window.history.replaceState({},'','/share/'+token);
    vi.stubGlobal('fetch',vi.fn(async(input:any)=>String(input).endsWith(`/shared/${token}`)?response({detail:'Shared report not found'},404):response({detail:'Sign in required'},401)));
    render(<App/>);
    expect(await screen.findByRole('heading',{name:'Report unavailable'})).toBeTruthy();
    expect(screen.getByText('This share link is invalid or has been revoked.')).toBeTruthy();
  });
});

describe('workspace graph editing',()=>{
  it('traps keyboard focus in dialogs, closes with Escape, and restores the trigger',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    vi.stubGlobal('fetch',vi.fn(async(input:any)=>{
      const url=String(input);
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-modal'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      return response({});
    }));
    render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    const trigger=screen.getByRole('button',{name:'Search workspace'});
    trigger.focus();
    fireEvent.click(trigger);
    const dialog=await screen.findByRole('dialog',{name:'Search workspace'});
    const search=screen.getByPlaceholderText('Search notes, tags, excerpts, and runs');
    const close=screen.getByRole('button',{name:'Close dialog'});
    await waitFor(()=>expect(document.activeElement).toBe(search));
    fireEvent.keyDown(search,{key:'Tab'});
    expect(document.activeElement).toBe(close);
    fireEvent.keyDown(close,{key:'Tab',shiftKey:true});
    expect(document.activeElement).toBe(search);
    fireEvent.keyDown(document,{key:'Escape'});
    await waitFor(()=>expect(screen.queryByRole('dialog',{name:'Search workspace'})).toBeNull());
    await waitFor(()=>expect(document.activeElement).toBe(trigger));
  });

  it('searches the workspace API and opens an exact page-numbered excerpt',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    const source={id:'source-1',entity_id:'paper-1',kind:'pdf',status:'ready',title:'Evidence paper',notes:'',tags:[]};
    const fetchMock=vi.fn(async(input:any)=>{
      const url=String(input);
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-search'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/sources'))return response([source]);
      if(url.includes('/search?'))return response({groups:{Excerpts:[{group:'Excerpts',object_type:'passage',object_id:'passage-7',source_id:'source-1',entity_id:'paper-1',title:'Evidence paper',page:7,snippet:'Exact microglia response excerpt.'}]},has_more:false});
      if(url.includes('/sources/source-1?'))return response({passages:[{id:'passage-7',page:7,text:'Exact microglia response excerpt.'}],dataset_version:null});
      return response([]);
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    fireEvent.click(screen.getByTitle('Search'));
    fireEvent.change(screen.getByPlaceholderText('Search notes, tags, excerpts, and runs'),{target:{value:'microglia response'}});
    await waitFor(()=>expect(fetchMock.mock.calls.some(([url])=>String(url).includes('/search?q=microglia%20response'))).toBe(true));
    fireEvent.click(await screen.findByRole('button',{name:/Evidence paper.*page 7/}));
    expect(await screen.findByText('Exact microglia response excerpt.')).toBeTruthy();
    expect(await screen.findByText('Page 7')).toBeTruthy();
    expect(fetchMock.mock.calls.some(([url])=>String(url).includes('/search?q=microglia%20response'))).toBe(true);
  });

  it('reopens a persisted saved graph view and its filters',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    const savedView={id:'view-1',name:'Question set',filters:{node_types:['question'],relation_types:['supports']}};
    vi.stubGlobal('fetch',vi.fn(async(input:any)=>{
      const url=String(input);
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-view'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/graph-views'))return response([savedView]);
      if(url.endsWith('/entities'))return response([{id:'question-1',type:'question',title:'Question',content:'',position:{x:0,y:0}}]);
      return response([]);
    }));render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    await screen.findByRole('option',{name:'Question set'});
    fireEvent.change(screen.getByLabelText('Saved graph views'),{target:{value:'view-1'}});
    expect((screen.getByLabelText('Type') as HTMLSelectElement).value).toBe('question');
    expect((screen.getByLabelText('Relationship') as HTMLSelectElement).value).toBe('supports');
  });

  it('adds question and note nodes with saved canvas positions and lists them',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    const saved:any[]=[];
    const fetchMock=vi.fn(async(input:any,init:any={})=>{
      const url=String(input),method=init.method||'GET';
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-graph'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities')&&method==='GET')return response(saved);
      if(url.endsWith('/entities')&&method==='POST'){
        const body=JSON.parse(init.body);saved.push({id:`node-${saved.length+1}`,...body});return response(saved[saved.length-1]);
      }
      if(url.endsWith('/activity')||url.endsWith('/edges')||url.endsWith('/memory'))return response([]);
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    for(const [type,title,notes] of [['question','How does X work?','Question evidence'],['note','Initial observation','A useful note']]){
      fireEvent.click(screen.getByRole('button',{name:saved.length?'Add node':'Add your first node'}));
      await screen.findByRole('heading',{name:'Add to workspace'});
      fireEvent.change(screen.getByLabelText('Node type'),{target:{value:type}});
      fireEvent.change(screen.getByLabelText('Title'),{target:{value:title}});
      fireEvent.change(screen.getByLabelText('Notes or evidence'),{target:{value:notes}});
      fireEvent.click(within(screen.getByRole('dialog',{name:'Add to workspace'})).getByRole('button',{name:'Add node'}));
      await waitFor(()=>expect(screen.queryByRole('heading',{name:'Add to workspace'})).toBeNull());
    }
    expect(saved).toHaveLength(2);
    expect(saved.every(n=>n.position&&Number.isFinite(n.position.x)&&Number.isFinite(n.position.y))).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:/List/}));
    expect(await screen.findByText('How does X work?')).toBeTruthy();
    expect(await screen.findByText('Initial observation')).toBeTruthy();
  });

  it('uploads a paper PDF through Sources and opens its source inspector',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    const source={id:'source-1',workspace_id:'ws-1',entity_id:'paper-1',title:'Uploaded paper',kind:'pdf',type:'paper',status:'queued',tags:['review'],notes:'Abstract'};
    let uploadBody:any=null;
    const fetchMock=vi.fn(async(input:any,init:any={})=>{
      const url=String(input),method=init.method||'GET';
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-source'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities'))return response([]);
      if(url.endsWith('/activity')||url.endsWith('/edges')||url.endsWith('/memory'))return response([]);
      if(url.endsWith('/sources')&&method==='POST'){uploadBody=init.body as FormData;return response(source)}
      if(url.endsWith('/sources')&&method==='GET')return response(uploadBody?[source]:[]);
      if(url.endsWith('/sources/source-1'))return response({...source,passages:[{id:'p1',page:2,text:'Evidence passage'}],dataset_version:null});
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    fireEvent.click(screen.getByRole('button',{name:/Sources/}));
    await screen.findAllByRole('heading',{name:'Sources'});
    fireEvent.click(screen.getByRole('button',{name:'Add a source'}));
    await screen.findByRole('heading',{name:'Add source'});
    fireEvent.change(screen.getByLabelText('Title'),{target:{value:'Uploaded paper'}});
    fireEvent.change(screen.getByLabelText('PDF file (up to 20 MB)'),{target:{files:[new window.File(['%PDF-test'],'paper.pdf',{type:'application/pdf'})]}});
    fireEvent.submit(screen.getByLabelText('Source type').closest('form')!);
    expect(await screen.findByRole('button',{name:/Uploaded paper/})).toBeTruthy();
    expect(uploadBody?.get('source_type')).toBe('pdf');
    expect((uploadBody?.get('upload') as File)?.size).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole('button',{name:/Uploaded paper/}));
    expect(await screen.findByText('Page 2')).toBeTruthy();
    expect(await screen.findByRole('button',{name:/Show on graph/})).toBeTruthy();
  });

  it('accepts a suggested edge into the graph and dismisses another without changing edges',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    const nodes=[
      {id:'question-1',type:'question',title:'Research question',content:'Question content'},
      {id:'paper-1',type:'paper',title:'First paper',content:'Evidence one'},
      {id:'paper-2',type:'paper',title:'Second paper',content:'Evidence two'},
    ];
    const proposals:any[]=[
      {id:'proposal-1',source_id:'question-1',target_id:'paper-1',source_title:'Research question',target_title:'First paper',relation:'grounded_by',explanation:'The cited excerpt supports this link.',evidence_excerpt_ids:['excerpt-1'],specialist:'Organizer',status:'proposed',decisions:[],created_at:'2026-01-01T10:00:00Z'},
      {id:'proposal-2',source_id:'question-1',target_id:'paper-2',source_title:'Research question',target_title:'Second paper',relation:'grounded_by',explanation:'A second cited relationship.',evidence_excerpt_ids:['excerpt-2'],specialist:'Organizer',status:'proposed',decisions:[],created_at:'2026-01-01T10:01:00Z'},
    ];
    const savedEdges:any[]=[];
    const fetchMock=vi.fn(async(input:any,init:any={})=>{
      const url=String(input),method=init.method||'GET';
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-proposals'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities'))return response(nodes);
      if(url.endsWith('/activity')||url.endsWith('/memory')||url.endsWith('/sources'))return response([]);
      if(url.endsWith('/edges'))return response(savedEdges);
      if(url.endsWith('/agents/provider'))return response({provider:'demo',label:'Demo provider',ready:true});
      if(url.endsWith('/agents/reviews'))return response([]);
      if(url.endsWith('/proposals')&&method==='GET')return response(proposals);
      if(url.includes('/proposals/')&&url.endsWith('/decision')&&method==='POST'){
        const proposalId=url.split('/').at(-2)!;
        const proposal=proposals.find(item=>item.id===proposalId)!;
        const body=JSON.parse(init.body);
        proposal.status=body.action==='accept'?'accepted':body.action==='dismiss'?'dismissed':'proposed';
        proposal.relation=body.relation||proposal.relation;
        proposal.explanation=body.explanation||proposal.explanation;
        proposal.decisions=[{specialist:'Researcher',action:body.action,reason:body.reason,outcome:proposal.status,created_at:'2026-01-01T10:02:00Z'}];
        if(body.action==='accept')savedEdges.push({id:'edge-1',source_id:proposal.source_id,target_id:proposal.target_id,relation:body.relation||proposal.relation});
        return response(proposal);
      }
      return response([]);
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    fireEvent.click(screen.getByRole('button',{name:/Activity/}));
    await screen.findByRole('heading',{name:'Suggested graph connections'});
    const reasons=screen.getAllByRole('textbox',{name:/Decision reason/});
    fireEvent.change(reasons[0],{target:{value:'The cited evidence supports this relationship.'}});
    fireEvent.click(screen.getAllByRole('button',{name:'Accept'})[0]);
    await waitFor(()=>expect(proposals[0].status).toBe('accepted'));
    await waitFor(()=>expect(savedEdges).toHaveLength(1));
    const editButton=screen.getAllByRole('button',{name:'Edit'})[0];
    fireEvent.click(editButton);
    fireEvent.change(screen.getByRole('textbox',{name:/Edited explanation/}),{target:{value:'Edited relationship explanation.'}});
    fireEvent.click(screen.getByRole('button',{name:'Save edit'}));
    await waitFor(()=>expect(proposals[1].explanation).toBe('Edited relationship explanation.'));
    expect(savedEdges).toHaveLength(1);
    fireEvent.change(screen.getAllByRole('textbox',{name:/Decision reason/})[0],{target:{value:'This relationship is not sufficiently useful.'}});
    fireEvent.click(screen.getAllByRole('button',{name:'Dismiss'})[0]);
    await waitFor(()=>expect(proposals[1].status).toBe('dismissed'));
    expect(savedEdges).toHaveLength(1);
    expect(fetchMock.mock.calls.some(([url,init])=>String(url).endsWith('/edges')&&(init as any)?.method==='POST')).toBe(false);
  });
});

describe('clustering plan approval workflow',()=>{
  it('creates an editable plan for an exact CSV version and shows the true queued state after approval',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    const csvDataset={id:'dataset-version-7',mode:'csv_version',source_id:'source-csv',title:'Study measurements',file_name:'study.csv',version:7,fingerprint:'sha256:abc123',row_count:48,columns:[{name:'age',type:'integer'},{name:'score',type:'number'},{name:'group',type:'text'}]};
    const demoDataset={id:'demo:clustering-v1',mode:'demo',title:'Synthetic clustering demo dataset',version:1,fingerprint:'fixture-clustering-v1',row_count:120,columns:[{name:'feature_1',type:'number'},{name:'feature_2',type:'number'}]};
    const question={id:'question-1',type:'question',title:'How do measurements cluster?',content:'Compare the measured features.'};
    const baseConfig={dataset_mode:'csv_version',dataset_version_id:csvDataset.id,feature_columns:['age','score'],preprocessing:'standardize',missing_value_strategy:'mean_impute',method:'kmeans',cluster_count:3,random_seed:17,evaluation_metrics:['silhouette','calinski_harabasz','davies_bouldin']};
    const makePlan=(revision:number,configuration:any,status='proposed',run:any=null)=>({id:`plan-${revision}`,workspace_id:'ws-1',question_id:question.id,question_title:question.title,template_id:'clustering',template_version:1,revision,dataset_mode:'csv_version',dataset_version_id:csvDataset.id,dataset_snapshot:csvDataset,configuration,planner_summary:'Editable K-means proposal.',status,created_at:`2026-03-0${revision}T10:00:00Z`,decisions:[],run});
    const storedPlans:any[]=[];let queuedRuns:any[]=[];
    const fetchMock=vi.fn(async(input:any,init:any={})=>{
      const url=String(input),method=init.method||'GET';
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-plans'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities'))return response([question]);
      if(url.endsWith('/activity')||url.endsWith('/edges')||url.endsWith('/memory')||url.endsWith('/sources')||url.endsWith('/agents/reviews')||url.endsWith('/proposals'))return response([]);
      if(url.endsWith('/agents/provider'))return response({provider:'demo',label:'Demo provider',ready:true});
      if(url.endsWith('/experiments/template'))return response({id:'clustering',version:1,name:'K-means clustering',description:'Cluster numeric features.',preprocessing_options:['none','standardize','minmax'],missing_value_strategies:['drop_rows','mean_impute'],methods:['kmeans'],evaluation_metrics:['silhouette','calinski_harabasz','davies_bouldin']});
      if(url.endsWith('/experiments/datasets'))return response({datasets:[demoDataset,csvDataset]});
      if(url.endsWith('/experiments/plans')&&method==='GET')return response(storedPlans);
      if(url.endsWith('/experiments/runs'))return response(queuedRuns);
      if(url.endsWith('/experiments/plans/propose')&&method==='POST'){
        const body=JSON.parse(init.body);
        const plan=makePlan(1,{...baseConfig,...body});
        storedPlans.unshift(plan);return response(plan);
      }
      if(url.endsWith('/experiments/plans/plan-1')&&method==='PATCH'){
        const body=JSON.parse(init.body);
        const plan=makePlan(2,body.configuration);
        storedPlans.unshift(plan);return response(plan);
      }
      if(url.endsWith('/experiments/plans/plan-2/decision')&&method==='POST'){
        const body=JSON.parse(init.body);
        const plan=storedPlans[0];plan.status='approved';plan.decisions.push({specialist:'Researcher',action:body.action,reason:body.reason,outcome:'queued',created_at:'2026-03-03T10:00:00Z'});
        const run={id:'run-1',plan_id:plan.id,revision:plan.revision,status:'queued',approved_configuration:plan.configuration,dataset_snapshot:plan.dataset_snapshot,created_at:'2026-03-03T10:00:00Z'};
        plan.run=run;queuedRuns=[run];return response({plan,run});
      }
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    fireEvent.click(screen.getByRole('button',{name:/Runs/}));
    fireEvent.change(screen.getByRole('combobox',{name:'Proposal dataset'}),{target:{value:csvDataset.id}});
    const generateProposal=screen.getByRole('button',{name:'Generate proposal'}) as HTMLButtonElement;
    await waitFor(()=>expect(generateProposal.disabled).toBe(false));
    fireEvent.click(generateProposal);
    expect(await screen.findByText(/Study measurements · CSV version 7/)).toBeTruthy();
    expect(screen.getAllByText(/sha256:abc123/)).toHaveLength(2);
    expect(JSON.parse(fetchMock.mock.calls.find(([url,init])=>String(url).endsWith('/experiments/plans/propose')&&(init as any)?.method==='POST')![1]!.body as string)).toMatchObject({dataset_mode:'csv_version',dataset_version_id:csvDataset.id});
    fireEvent.change(screen.getByRole('spinbutton',{name:'Cluster count'}),{target:{value:'4'}});
    fireEvent.change(screen.getByRole('textbox',{name:'Revision reason'}),{target:{value:'Use four clusters for review.'}});
    fireEvent.click(screen.getByRole('button',{name:'Save as new revision'}));
    expect(await screen.findByRole('heading',{name:/Revision 2/})).toBeTruthy();
    fireEvent.change(screen.getByRole('textbox',{name:'Plan decision reason'}),{target:{value:'The exact data and settings are approved.'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve and run'}));
    expect(await screen.findByText('Run state: queued')).toBeTruthy();
    expect(await screen.findByText('Waiting for the experiment worker to claim this approved run.')).toBeTruthy();
    expect(queuedRuns).toHaveLength(1);
    const approvalCall=fetchMock.mock.calls.find(([url,init])=>String(url).endsWith('/experiments/plans/plan-2/decision')&&(init as any)?.method==='POST');
    expect(JSON.parse(approvalCall![1]!.body as string)).toEqual({action:'approve',reason:'The exact data and settings are approved.'});
  });

  it('shows completed run scores, visualization details, links, and execution logs',async()=>{
    window.history.replaceState({},'','/workspace/ws-1');
    const question={id:'question-1',type:'question',title:'Which measurements cluster?'};
    const dataset={id:'demo:clustering-v1',mode:'demo',title:'Synthetic clustering demo dataset',version:1,fingerprint:'fixture-clustering-v1',row_count:120,columns:[{name:'feature_1',type:'number'},{name:'feature_2',type:'number'}]};
    const configuration={dataset_mode:'demo',dataset_version_id:null,feature_columns:['feature_1','feature_2'],preprocessing:'standardize',missing_value_strategy:'mean_impute',method:'kmeans',cluster_count:3,random_seed:17,evaluation_metrics:['silhouette']};
    const plan:any={id:'plan-1',workspace_id:'ws-1',question_id:question.id,question_title:question.title,template_id:'clustering',template_version:1,revision:1,dataset_mode:'demo',dataset_snapshot:dataset,configuration,planner_summary:'Reviewable clustering plan.',status:'proposed',created_at:'2026-03-01T10:00:00Z',decisions:[],run:null};
    const run={id:'run-1',plan_id:plan.id,revision:1,question_id:question.id,question_title:question.title,status:'succeeded',approved_configuration:configuration,dataset_snapshot:dataset,created_at:'2026-03-01T10:00:00Z',started_at:'2026-03-01T10:00:01Z',finished_at:'2026-03-01T10:00:02Z',attempts:1,error:'',result:{metrics:{silhouette:{value:0.612345,available:true,sample_size:120,reason:null}},feature_columns:configuration.feature_columns,observed_cluster_count:3,dataset:{usable_row_count:120},dependency_versions:{python:'3.14.0',scikit_learn:'1.7.2',numpy:'2.3.4'},visualization:{description:'Plot uses the two selected features; no dimensionality reduction.',dimensionality_reduction:null}},artifacts:[{id:'cluster-plot',file_name:'cluster-plot.svg',media_type:'image/svg+xml',url:'/api/workspaces/ws-1/experiments/runs/run-1/artifacts/cluster-plot'}],logs:'Fitted K-means.\\nsilhouette=0.612345.\\nPublished result and plot artifact idempotently.'};
    const variantPlan:any={...plan,id:'plan-variant',revision:2,parent_run_id:'run-1',planner_summary:'Copied what-if proposal linked to the baseline.',status:'proposed'};
    const revisedVariantPlan:any={...variantPlan,id:'plan-variant-revised',revision:3,configuration:{...configuration,cluster_count:4}};
    const variantRun={...run,id:'run-2',plan_id:revisedVariantPlan.id,parent_run_id:'run-1',revision:3,status:'succeeded',approved_configuration:revisedVariantPlan.configuration,result:{...run.result,metrics:{silhouette:{value:0.701234,available:true,sample_size:120,reason:null}},observed_cluster_count:4},specialists:[{specialist:'Controller',activation_reason:'Linked baseline and variant both succeeded.',status:'completed',completion:'Activated Reviewer.'},{specialist:'Reviewer',activation_reason:'Comparison-ready run pair.',status:'completed',completion:'Compared measured metrics.'}]};
    let storedPlans:any[]=[],storedRuns:any[]=[];
    const fetchMock=vi.fn(async(input:any,init:any={})=>{
      const url=String(input),method=init.method||'GET';
      if(url.endsWith('/auth/session'))return response({user,csrf_token:'csrf-results'});
      if(url.endsWith('/workspaces'))return response([workspace]);
      if(url.endsWith('/entities'))return response([question]);
      if(url.endsWith('/activity')||url.endsWith('/edges')||url.endsWith('/memory')||url.endsWith('/sources')||url.endsWith('/agents/reviews')||url.endsWith('/proposals'))return response([]);
      if(url.endsWith('/agents/provider'))return response({provider:'demo',label:'Demo provider',ready:true});
      if(url.endsWith('/experiments/template'))return response({id:'clustering',version:1,name:'K-means clustering',description:'Cluster numeric features.',preprocessing_options:['none','standardize','minmax'],missing_value_strategies:['drop_rows','mean_impute'],methods:['kmeans'],evaluation_metrics:['silhouette']});
      if(url.endsWith('/experiments/datasets'))return response({datasets:[dataset]});
      if(url.endsWith('/experiments/plans')&&method==='GET')return response(storedPlans);
      if(url.endsWith('/experiments/runs')&&method==='GET')return response(storedRuns);
      if(url.endsWith('/experiments/plans/propose')&&method==='POST'){storedPlans=[plan];return response(plan)}
      if(url.endsWith('/experiments/plans/plan-1/decision')&&method==='POST'){plan.status='approved';plan.run=run;storedRuns=[run];return response({plan,run})}
      if(url.endsWith('/experiments/runs/run-1/what-if')&&method==='POST'){storedPlans.push(variantPlan);return response(variantPlan)}
      if(url.endsWith('/experiments/plans/plan-variant')&&method==='PATCH'){variantPlan.status='superseded';storedPlans.push(revisedVariantPlan);return response(revisedVariantPlan)}
      if(url.endsWith('/experiments/plans/plan-variant-revised/decision')&&method==='POST'){revisedVariantPlan.status='approved';revisedVariantPlan.run=variantRun;storedRuns=[run,variantRun];return response({plan:revisedVariantPlan,run:variantRun})}
      if(url.endsWith('/experiments/runs/run-1')&&method==='GET')return response(run);
      if(url.endsWith('/experiments/runs/run-2')&&method==='GET')return response(variantRun);
      if(url.endsWith('/experiments/runs/run-2/comparison'))return response({baseline_run_id:'run-1',variant_run_id:'run-2',baseline_configuration:configuration,variant_configuration:variantRun.approved_configuration,changed_settings:{cluster_count:{baseline:3,variant:4}},baseline_dataset:dataset,variant_dataset:dataset,dataset_changed:false,interpretation_notes:[],metrics:{silhouette:{baseline:0.612345,variant:0.701234,difference:0.088889,available:true,reason:null}}});
      return response({});
    });
    vi.stubGlobal('fetch',fetchMock);render(<App/>);
    await screen.findByRole('heading',{name:'Graph'});
    fireEvent.click(screen.getByRole('button',{name:/Runs/}));
    const generate=await screen.findByRole('button',{name:'Generate proposal'});
    await waitFor(()=>expect((generate as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(generate);
    await screen.findByRole('heading',{name:/Revision 1/});
    expect(screen.queryByRole('heading',{name:'Research Memory'})).toBeNull();
    fireEvent.change(screen.getByRole('textbox',{name:'Plan decision reason'}),{target:{value:'Approved for execution.'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve and run'}));
    expect(await screen.findByText(/Silhouette 0.6123/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'View results for run-1'}));
    expect(await screen.findByRole('heading',{name:'Run results · run-1'})).toBeTruthy();
    expect(screen.getByText('0.6123')).toBeTruthy();
    expect(screen.getByText(/no dimensionality reduction/)).toBeTruthy();
    expect(screen.getByText(/scikit-learn 1.7.2/)).toBeTruthy();
    expect(screen.getByText(/Published result and plot artifact idempotently/)).toBeTruthy();
    expect(screen.getByRole('link',{name:'Open private plot artifact'}).getAttribute('href')).toContain('/artifacts/cluster-plot');
    expect(screen.getByRole('button',{name:'Which measurements cluster?'})).toBeTruthy();
    expect(screen.getByRole('button',{name:'Revision 1'})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Create what-if proposal from frozen settings'}));
    expect(await screen.findByRole('heading',{name:/Revision 2/})).toBeTruthy();
    expect((screen.getByRole('spinbutton',{name:'Cluster count'}) as HTMLInputElement).value).toBe('3');
    expect(screen.getByText('Copied what-if proposal linked to the baseline.')).toBeTruthy();
    fireEvent.change(screen.getByRole('spinbutton',{name:'Cluster count'}),{target:{value:'4'}});
    fireEvent.change(screen.getByRole('textbox',{name:'Revision reason'}),{target:{value:'Compare k=4 against the baseline.'}});
    fireEvent.click(screen.getByRole('button',{name:'Save as new revision'}));
    expect(await screen.findByRole('heading',{name:/Revision 3/})).toBeTruthy();
    fireEvent.change(screen.getByRole('textbox',{name:'Plan decision reason'}),{target:{value:'Approve the k=4 variant.'}});
    await waitFor(()=>expect((screen.getByRole('button',{name:'Approve and run'}) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button',{name:'Approve and run'}));
    expect(await screen.findByRole('button',{name:'View results for run-2'})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'View results for run-2'}));
    expect(await screen.findByRole('button',{name:'Compare with baseline'})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Compare with baseline'}));
    expect(await screen.findByRole('heading',{name:'Baseline vs variant'})).toBeTruthy();
    expect(screen.getByText('3 → 4')).toBeTruthy();
    expect(screen.getByText('+0.0889')).toBeTruthy();
    expect(screen.getByText(/activated the Reviewer/)).toBeTruthy();
    expect(fetchMock.mock.calls.some(([url,init])=>String(url).endsWith('/experiments/runs/run-1/what-if')&&(init as any)?.method==='POST')).toBe(true);
  });
});
