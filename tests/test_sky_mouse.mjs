import {test} from 'node:test';
import assert from 'node:assert/strict';
import {executeOne} from '../hs_observer/sky_mouse.mjs';

const observation={window:{id:1,app:'mock'},screenshots:[{id:'fresh'}]};
const bounds={width:100,height:100};
test('click and immediate observation use bound screenshot/window',async()=>{
  const calls=[];
  const sky={click:async x=>calls.push(x),get_window_state:async x=>{calls.push(x);return 'next';}};
  assert.equal(await executeOne(sky,observation,{kind:'click',point:{x:10,y:20}},bounds),'next');
  assert.equal(calls.length,2);assert.equal(calls[0].screenshotId,'fresh');
  assert.equal(calls[0].window,observation.window);
});
test('drag supported coordinates and refresh',async()=>{
  let args; const sky={drag:async x=>{args=x;},get_window_state:async()=>({})};
  await executeOne(sky,observation,{kind:'drag',from:{x:1,y:2},to:{x:3,y:4}},bounds);
  assert.equal(args.from_x,1);assert.equal(args.to_y,4);
});
test('invalid coordinates never send input',async()=>{
  const sky={click:async()=>assert.fail('input should not run')};
  await assert.rejects(executeOne(sky,observation,{kind:'click',point:{x:-1,y:2}},bounds));
});
test('unknown outcome is propagated without retry',async()=>{
  let n=0;const sky={click:async()=>{n++;throw Error('failed');}};
  await assert.rejects(executeOne(sky,observation,{kind:'click',point:{x:1,y:2}},bounds));
  assert.equal(n,1);
});
