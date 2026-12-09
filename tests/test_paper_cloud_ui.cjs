'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8');
test('cloud uses explicit private header and no stored owner secret or polling',()=>{
 const js=read('static/paper_cloud.js');
 assert.match(js,/X-Nova-Paper-Token/);assert.match(js,/cache:'no-store'/);
 assert.doesNotMatch(js,/localStorage|sessionStorage\.setItem|setInterval|WebSocket|\/api\/(?:order|trade|broker)/);
 assert.match(js,/event_id:crypto\.randomUUID\(\)/);assert.match(js,/request\('event',pending\)/);
 assert.match(js,/pagehide',clear/);
});
test('local account kept separate and cloud assets versioned',()=>{
 const html=read('static/index.html'),sw=read('static/sw.js');
 assert.match(html,/id="paperCreateForm"/);assert.match(html,/id="paperCloudConnect"/);assert.match(html,/type="password" autocomplete="off"/);
 assert.match(sw,/\/static\/paper_cloud\.js/);assert.match(sw,/paper1-cloud1/);assert.match(sw,/url\.pathname\.startsWith\('\/api\/'\)/);
});
