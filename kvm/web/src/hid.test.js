import {test} from 'node:test'
import assert from 'node:assert/strict'
import {keyReport,clamp,supports,routeName} from './hid.js'
test('HID boot reports, rollover and physical keys',()=>{
  assert.deepEqual(keyReport(['ControlLeft','ShiftRight','KeyA','KeyA','F12','Delete']),{keys:[4,0x45,0x4c],modifiers:33})
  assert.deepEqual(keyReport(['KeyA','KeyB','KeyC','KeyD','KeyE','KeyF','KeyG']),{keys:[],modifiers:0})
  assert.deepEqual(keyReport(['NumpadEnter','ArrowUp','NotAKey']),{keys:[0x58,0x52],modifiers:0})
  assert.equal(supports('OSLeft'),false)
})
test('relative axes and unknown route',()=>{
  assert.equal(clamp(-400),-127)
  assert.equal(clamp(400),127)
  assert.equal(clamp(0.8),0)
  assert.equal(routeName(255),'未知')
})
