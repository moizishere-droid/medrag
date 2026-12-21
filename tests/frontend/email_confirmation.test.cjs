// Exercise the actual generated confirmation page's browser script offline.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const python = process.platform === 'win32' ? 'python' : 'python3';
const html = execFileSync(python, ['-c',
  "from types import SimpleNamespace; from medrag.api.email_verification import confirmation_page; print(confirmation_page(SimpleNamespace(public_origin='https://medrag.example.com')))"],
  {cwd: root, env: {...process.env, PYTHONPATH: path.join(root, 'backend', 'src'), PYTHONIOENCODING: 'utf-8'}, encoding:'utf8'});
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const token = 'a'.repeat(43);

function setup(hash = '#token=' + token, {ok=true, error=false}={}) {
  const calls=[], historyCalls=[], redirects=[];
  const status={textContent:''};
  let handler;
  const workspaceUrl=html.match(/data-workspace-url="([^"]+)"/)[1];
  const button={disabled:false, dataset:{workspaceUrl}, addEventListener:(event,fn)=>{assert.equal(event,'click'); handler=fn;}};
  vm.runInNewContext(script, {
    URLSearchParams,
    location:{hash, pathname:'/api/auth/verify-email', replace:url=>redirects.push(url)},
    history:{replaceState:(...args)=>historyCalls.push(args)},
    document:{getElementById:id=>id==='confirm'?button:status},
    fetch:async (url,options)=>{
      calls.push({url,options});
      if (error) throw new Error('Synthetic network error');
      return {ok, json:async()=>ok?{status:'verified'}:{detail:'Confirmation expired.'}};
    },
  });
  return {calls,historyCalls,redirects,status,button,click:()=>handler()};
}

test('email link opening does not consume token before an explicit click', async()=>{
  const app=setup();
  assert.equal(app.calls.length,0);
  assert.equal(app.redirects.length,0);
  assert.equal(app.historyCalls[0][2],'/api/auth/verify-email');
  await app.click();
  assert.equal(app.calls[0].url,'/api/auth/verify-email');
  assert.equal(app.calls[0].options.method,'POST');
  assert.equal(app.calls[0].options.credentials,'same-origin');
  assert.equal(JSON.parse(app.calls[0].options.body).token,token);
  assert.match(app.status.textContent,/Email confirmed/);
  assert.equal(app.button.disabled,true);
  assert.deepEqual(app.redirects,['https://medrag.example.com/?page=workspace']);
});
test('invalid links show an error without sending a request',()=>{
  const app=setup('#token=invalid');
  assert.equal(app.button.disabled,true);
  assert.match(app.status.textContent,/Invalid confirmation link/);
  assert.equal(app.calls.length,0);
  assert.equal(app.redirects.length,0);
});
test('expired links and temporary delivery failures remain retryable',async()=>{
  const expired=setup(undefined,{ok:false});
  await expired.click();
  assert.equal(expired.status.textContent,'Confirmation expired.');
  assert.equal(expired.button.disabled,false);
  assert.equal(expired.redirects.length,0);
  const offline=setup(undefined,{error:true});
  await offline.click();
  assert.match(offline.status.textContent,/Could not reach MedRAG/);
  assert.equal(offline.button.disabled,false);
  assert.equal(offline.redirects.length,0);
});
