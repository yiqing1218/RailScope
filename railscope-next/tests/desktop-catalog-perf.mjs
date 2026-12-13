import assert from 'node:assert/strict'
import {setTimeout as sleep} from 'node:timers/promises'

const address = process.env.RAILSCOPE_CDP ?? 'http://127.0.0.1:9229'
const pages = await (await fetch(address + '/json/list')).json()
const page = pages.find(item => item.type === 'page' && item.title === 'RailScope Next')
assert.ok(page, '打开启用 CDP 的 RailScope Next 桌面版')
const socket = new WebSocket(page.webSocketDebuggerUrl)
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, {once: true})
  socket.addEventListener('error', reject, {once: true})
})
let request = 0
function evaluate(expression) {
  return new Promise((resolve, reject) => {
    const id = ++request
    const timer = setTimeout(() => {socket.removeEventListener('message', receive);reject(new Error(expression))}, 5000)
    function receive({data}) {
      const message = JSON.parse(data)
      if (message.id !== id) return
      socket.removeEventListener('message', receive)
      clearTimeout(timer)
      if (message.result?.exceptionDetails) reject(new Error(message.result.exceptionDetails.exception.description))
      else resolve(message.result?.result?.value)
    }
    socket.addEventListener('message', receive)
    socket.send(JSON.stringify({id, method: 'Runtime.evaluate', params: {returnByValue: true, expression}}))
  })
}
const query = selector => `document.querySelector(${JSON.stringify(selector)})`
const button = (root, text) => `[...document.querySelectorAll(${JSON.stringify(root+' button')})].find(el=>el.textContent.trim()===${JSON.stringify(text)})`
function input(selector, value) {
  return `(()=>{const el=${query(selector)};Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,${JSON.stringify(value)});el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))})()`
}
async function wait(condition, description) {
  const end = performance.now() + 120000
  while (performance.now() < end) {
    const found = await evaluate(condition)
    if (found) return found
    await sleep(20)
  }
  throw new Error(description)
}
async function measure(action, ready, description) {
  const start = performance.now()
  await evaluate(action)
  await wait(ready, description)
  return Math.round(performance.now() - start)
}

try {
  assert.equal(await evaluate(`${query('.snapshot')}.textContent.trim()`), 'china-osm-202609-v3')
  await evaluate(`${query('dialog[open] button[aria-label="退出介绍"]')}?.click()`)
  await evaluate(`${button('.top nav','地图')}.click()`)
  const clear = query('.catalog-dock button[aria-label="清空搜索"]')
  await evaluate(`${clear}?.click();${query('.catalog-dock button.back')}?.click()`)
  const trains = button('.categories','铁路线路')
  await wait(`Boolean(${trains})`, '重置目录')
  const rows = query('.catalog-dock .result-row')
  const more = query('.catalog-dock .more')
  const expand = await measure(`${trains}.click()`, `Boolean(${rows}&&${more})`, '首次展开铁路目录')
  const search = await measure(input('input[aria-label="搜索交通实体"]', '京沪'),
    `[...document.querySelectorAll('.catalog-dock .result-row')].some(row=>row.textContent.includes('京沪'))`, '京沪搜索')
  await evaluate(`${clear}.click()`)
  await wait(`Boolean(${rows}&&${more})`, '恢复分页')
  const listHeight = `parseFloat(${query('.catalog-dock .results > div')}.style.height)`
  const before = await evaluate(listHeight)
  const page = await measure(`${more}.click()`, `${listHeight}>${before}`, '下一页完成')
  await evaluate(`${button('.top nav','建设动画')}.click()`)
  await wait(`Boolean(${query('[aria-label=路网范围]')})`, '建设目录')
  await evaluate(`(()=>{const el=${query('[aria-label=路网范围]')};el.value=[...el.options].find(option=>option.value.startsWith('上海')).value;el.dispatchEvent(new Event('change',{bubbles:true}))})()`)
  const play = button('.history-console','播放')
  await wait(`Boolean(${play}&&!${play}.disabled)`, '读取建设时间轴')
  await evaluate(`${play}.click()`)
  const list = query('.history-list')
  const old = await evaluate(`${list}.textContent`)
  const history = await measure(input('.history-library input[aria-label="筛选线路"]', '2号线'),
    `${list}.textContent!==${JSON.stringify(old)}`, '播放中筛选建设目录')
  console.log(JSON.stringify({snapshot: 'china-osm-202609-v3', milliseconds: {expand, search, page, history}}))
} finally {
  socket.close()
}
