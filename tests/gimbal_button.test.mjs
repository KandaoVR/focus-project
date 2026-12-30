import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const handlers = readFileSync(new URL('../focus/gimbal.js', import.meta.url), 'utf8')
  .replace('export function', 'function')

function panel(t) {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] })
  const pad = {
    setPointerCapture() {},
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 100, height: 100 }),
  }
  const knob = { style: {} }
  const requests = []
  const context = vm.createContext({
    $: id => ({ pad, knob })[id],
    act(name, arg) {
      requests.push([name, arg])
    },
    document: new EventTarget(),
    window: new EventTarget(),
    setTimeout, clearTimeout, setInterval, clearInterval,
  })
  const binding = vm.runInContext(handlers + "\nbindGimbal($('pad'), $('knob'), act)", context)
  return {
    pad, knob,
    press(target) { pad.onpointerdown({ target, pointerId: 1, button: 0 }) },
    release() { pad.onpointerup({ pointerId: 1 }) },
    async expect(...commands) {
      await binding.flushed()
      assert.deepEqual(requests, commands.map(command => ['gimbal', command]))
    },
  }
}

for (const dir of ['left', 'right', 'up', 'down']) {
  test('short tap sends exactly one ' + dir + ' step', async t => {
    const control = panel(t)
    control.press({ dataset: { dir } })
    t.mock.timers.tick(100)
    control.release()
    t.mock.timers.tick(1000)
    await control.expect(dir + ':step')
  })
}

test('holding an arrow starts once at speed 20 and stops on release', async t => {
  const control = panel(t)
  control.press({ dataset: { dir: 'right' } })
  t.mock.timers.tick(180)
  t.mock.timers.tick(5000)
  control.release()
  t.mock.timers.tick(1000)
  await control.expect('right:20', 'stop')
})

test('dragging the knob changes direction at speed 60 and stops at center or release', async t => {
  const control = panel(t)
  control.press(control.knob)
  const move = (clientX, clientY) => control.pad.onpointermove({ pointerId: 1, clientX, clientY })
  move(80, 50)
  t.mock.timers.tick(5000)
  move(83, 51)
  move(50, 15)
  move(50, 50)
  move(20, 50)
  control.release()
  t.mock.timers.tick(1000)
  await control.expect('right:60', 'up:60', 'stop', 'left:60', 'stop')
})

test('a cancelled tap sends no movement', async t => {
  const control = panel(t)
  control.press({ dataset: { dir: 'down' } })
  control.pad.onpointercancel({ pointerId: 1 })
  t.mock.timers.tick(1000)
  await control.expect()
})
