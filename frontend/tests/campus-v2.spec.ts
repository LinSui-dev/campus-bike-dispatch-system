import { expect, test } from '@playwright/test'
import type { Locator, Page, TestInfo } from '@playwright/test'
import type { Scenario } from '../src/types'

const map = (page: Page) => page.locator('.campus-map')
const frame = (page: Page) => page.locator('.map-frame')
const base = (page: Page) => page.locator('.campus-base-image')
const status = (page: Page) => page.getByTestId('runtime-status')
const actions = (page: Page) => page.locator('.run-actions')

async function box(locator: Locator) {
  const result = await locator.boundingBox()
  if (!result) throw new Error('地图或图层尚未显示')
  return result
}
async function go(page: Page, name: string) {
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name, exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name, exact: true })).toBeVisible()
}
async function shot(page: Page, info: TestInfo, name: string) {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
  await page.screenshot({ path: info.outputPath(name + '.png'), animations: 'disabled', fullPage: true })
}
async function drag(page: Page, dx: number, dy: number) {
  const { x, y, width, height } = await box(map(page))
  await page.mouse.move(x + width * 0.5 - dx / 2, y + height * 0.36 - dy / 2)
  await page.mouse.down()
  await page.mouse.move(x + width * 0.5 + dx / 2, y + height * 0.36 + dy / 2, { steps: 7 })
  await page.mouse.up()
}
async function fitCentered(page: Page) {
  await expect.poll(async () => {
    const image = await box(base(page))
    const viewport = await box(map(page))
    return Math.max(Math.abs(image.x + image.width / 2 - viewport.x - viewport.width / 2),
      Math.abs(image.y + image.height / 2 - viewport.y - viewport.height / 2))
  }).toBeLessThanOrEqual(1)
  const image = await box(base(page))
  const viewport = await box(map(page))
  expect(image.width).toBeLessThan(viewport.width)
  expect(image.height).toBeLessThan(viewport.height)
}
async function zoomIn(page: Page) {
  const previous = (await box(base(page))).width
  await page.getByRole('button', { name: 'Zoom in' }).click()
  await expect.poll(async () => (await box(base(page))).width).toBeGreaterThan(previous)
}

type FixtureRequest = { method: string; path: string; body?: unknown }
async function fixture<T>(page: Page, request: FixtureRequest): Promise<T> {
  return page.evaluate(async ({ method, path, body }) => {
    const modulePath = '/src/mocks/transport.ts'
    const { mock } = await import(modulePath)
    return mock.request(method, path, body)
  }, request)
}
const mergeWrites = (page: Page) => page.evaluate(() =>
  (JSON.parse(sessionStorage.getItem('bike-simulation-fixture-v1-requests') || '[]') as FixtureRequest[])
    .filter(row => row.path === '/fixture/merge'))

test.afterEach(async ({ page }) => {
  expect((await page.pageErrors()).map(error => error.message)).toEqual([])
})

test('v2 地图四边拖动、缩放后选址与窄屏', async ({ page }, info) => {
  await page.goto('/#/stations')
  await expect(page.locator('[data-station]')).toHaveCount(4)
  await fitCentered(page)
  const viewport = await box(map(page))
  await page.getByRole('button', { name: '在地图上选址' }).click()
  await map(page).click({ position: { x: viewport.width / 2, y: 3 } })
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.getByRole('button', { name: '取消地图选址' }).click()
  await page.getByLabel('显示道路').check()
  // A long, narrow image can still fit vertically after several zoom steps.
  while ((await box(base(page))).height < viewport.height + 40) await zoomIn(page)
  for (const [side, dx, dy] of [['left', 420, 0], ['right', -420, 0], ['top', 0, 240], ['bottom', 0, -240]] as const) {
    for (let i = 0; i < 5; i++) await drag(page, dx, dy)
    await expect.poll(async () => {
      const img = await box(base(page))
      const view = await box(map(page))
      const delta = {
        left: img.x - view.x, right: img.x + img.width - view.x - view.width,
        top: img.y - view.y, bottom: img.y + img.height - view.y - view.height,
      }
      return Math.abs(delta[side])
    }, { message: '底图到达 ' + side + ' 边' }).toBeLessThanOrEqual(2)
    await frame(page).screenshot({ path: info.outputPath('map-edge-' + side + '.png'), animations: 'disabled' })
  }
  const before = await box(base(page))
  const mapBefore = await box(map(page))
  await page.getByRole('button', { name: '在地图上选址' }).click()
  const after = await box(base(page))
  const mapAfter = await box(map(page))
  expect(after.width).toBe(before.width)
  expect(after.x - mapAfter.x).toBeCloseTo(before.x - mapBefore.x, 0)
  expect(after.y - mapAfter.y).toBeCloseTo(before.y - mapBefore.y, 0)
  await map(page).click({ position: { x: 150, y: 140 } })
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByLabel('X（像素）')).not.toHaveValue('0')
  await expect(dialog.getByLabel('Y（像素）')).not.toHaveValue('0')
  await shot(page, info, 'map-zoom-placement')
  await dialog.getByRole('button', { name: '取消' }).click()
  await page.setViewportSize({ width: 470, height: 1000 })
  await page.getByRole('button', { name: '全图' }).click()
  await fitCentered(page)
  await expect(map(page)).toHaveCSS('overflow', 'hidden')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(470)
  await shot(page, info, 'map-narrow')

  await fixture(page, { method: 'PATCH', path: '/stations/s1', body: { initial_stock: 0 } })
  await fixture(page, { method: 'PATCH', path: '/stations/s3', body: { initial_stock: 20 } })
  await page.setViewportSize({ width: 1440, height: 1040 })
  await page.goto('/#/overview')
  await page.reload()
  await page.getByLabel('库存热力图').check()
  for (const [id, band, count, percent] of [
    ['s1', 'empty', 0, 0], ['s2', 'mid', 10, 50], ['s3', 'full', 20, 100],
  ]) {
    const pin = page.locator('[data-station=' + id + ']')
    await expect(pin.locator('[data-inventory-band=' + band + ']')).toHaveText(String(count))
    await expect(pin).toHaveAttribute('aria-label', new RegExp('可借库存占容量 ' + percent + '%'))
  }
  await shot(page, info, 'map-inventory-bands')
})

test('v2 合并多选、冲突、出界、来源变化、保存失败及取消', async ({ page }, info) => {
  await page.goto('/#/control')
  await expect(status(page)).toHaveText('空闲')
  await page.getByRole('button', { name: '复制场景' }).click()
  await page.getByLabel('场景名称', { exact: true }).fill('早课第二组')
  await page.getByLabel('开始时刻（当天分钟）').fill('450')
  await page.getByRole('button', { name: '创建场景', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('已保存 早课第二组')
  const sources = await fixture<{ items: Scenario[] }>(page, { method: 'GET', path: '/scenarios' })
  const source = sources.items.find(item => item.name === '早课第二组')!
  const open = () => page.getByRole('button', { name: '合并已有场景' }).click()
  await open()
  const dialog = page.getByRole('dialog', { name: '合并已有场景' })
  const create = dialog.getByRole('button', { name: '创建合并副本' })
  const preview = dialog.getByRole('button', { name: '预览合并' })
  const name = dialog.getByLabel('新场景名称')
  const duration = dialog.getByLabel('合并时长（分钟）')
  await name.fill('演示合并')
  await dialog.getByRole('checkbox', { name: '早课 07:00 至 09:00', exact: true }).check()
  await dialog.getByRole('checkbox', { name: /早课第二组/ }).check()
  await duration.fill('120')
  await preview.click()
  await expect(dialog.getByRole('alert')).toContainText('超出目标范围')
  await expect(name).toHaveValue('演示合并')
  await duration.fill('180')
  await preview.click()
  const result = dialog.getByRole('region', { name: '合并结果' })
  await expect(result).toContainText('2 条有向 OD，预计 120 次')
  await expect(result).toContainText('重叠时段的同向需求率相加')
  await expect(result.getByRole('cell', { name: '0.6', exact: true })).toHaveCount(2)
  await result.getByText('查看各 OD 的有效需求率').click()
  await expect(result.getByRole('cell', { name: '09:30 至 10:00' })).toHaveCount(2)
  await shot(page, info, 'merge-preview')
  await fixture<Scenario>(page, { method: 'PATCH', path: '/scenarios/' + source.id, body: { description: '预览后修改' } })
  await create.click()
  await expect(dialog.getByRole('alert')).toContainText('来源内容已变化')
  await expect(create).toBeDisabled()
  await expect(name).toHaveValue('演示合并')
  await shot(page, info, 'merge-source-changed')

  await preview.click()
  await expect(create).toBeEnabled()
  await duration.fill('181')
  await expect(create).toBeDisabled()
  await dialog.getByRole('button', { name: '取消' }).click()
  expect(await mergeWrites(page)).toHaveLength(1)

  const mock = page.locator('.mock-controls')
  await mock.locator('summary').click()
  await mock.getByRole('button', { name: '注入合并保存失败' }).click()
  await mock.locator('summary').click()
  await open()
  await name.fill('演示合并')
  await duration.fill('180')
  await dialog.getByRole('checkbox', { name: '早课 07:00 至 09:00', exact: true }).check()
  await dialog.getByRole('checkbox', { name: /早课第二组/ }).check()
  await preview.click()
  await create.click()
  await expect(dialog.getByRole('alert')).toContainText('虚拟场景保存失败')
  await expect(name).toHaveValue('演示合并')
  await expect(create).toBeEnabled()
  await create.click()
  await expect(page.getByRole('status')).toContainText('已保存 演示合并')
  await expect(page.getByLabel('场景名称', { exact: true })).toHaveValue('演示合并')
  const writes = await mergeWrites(page)
  expect(writes).toHaveLength(3)
  expect(writes[1].body).toEqual(writes[2].body)
  const merged = await fixture<Scenario>(page, {
    method: 'GET', path: '/scenarios/' + (writes[2].body as { id: string }).id,
  })
  expect(merged.is_preset).toBe(false)
  expect(merged.od_demands[0].periods.at(-1)).toEqual({ start_min: 150, end_min: 180, multiplier: 0 })
})

test('v2 全天预设、库存热力、自动调度、事件和暂停刷新恢复', async ({ page }, info) => {
  await page.goto('/#/control')
  await expect(status(page)).toHaveText('空闲')
  await page.getByLabel('调度策略').selectOption('greedy')
  await page.getByLabel('初始倍速').fill('120')
  await page.getByLabel('自动调度', { exact: true }).check()
  await go(page, '运营总览')
  await page.getByRole('combobox', { name: '运行场景' }).selectOption('campus-class-day')
  await page.getByLabel('库存热力图').check()
  await expect(page.locator('[data-station=s1]')).toContainText('10')
  await expect(page.locator('[data-station=s1] [data-inventory-band=mid]')).toHaveCount(1)
  await actions(page).getByRole('button', { name: '开始仿真' }).click()
  const activity = page.getByRole('row').filter({ hasText: '大型活动' })
  const exam = page.getByRole('row').filter({ hasText: '考试周' })
  const road = page.getByRole('row').filter({ hasText: '道路施工' })
  await expect(activity).toContainText('已预告')
  await expect(exam).toContainText('生效中')
  await expect(road).toHaveCount(0)
  await expect(page.locator('[data-fleet]')).toHaveCount(2)
  await expect(page.getByText('自动调度已开启', { exact: true })).toBeVisible()
  await expect(activity).toContainText('生效中')
  await expect(road).toContainText('生效中')
  await expect(activity).toContainText('已结束')
  await expect(page.locator('[data-closed-edge=e2]')).toHaveCount(1)
  await shot(page, info, 'run-events-heatmap')
  await expect(road).toContainText('已结束', { timeout: 8000 })
  await expect(page.locator('[data-closed-edge=e2]')).toHaveCount(0)
  const truck = page.locator('[data-fleet]').first()
  await expect(truck).toHaveAttribute('aria-label', /载货行驶，载量 4 \/ 20 辆/, { timeout: 17000 })
  const depart = await truck.getAttribute('data-position')
  await expect(truck).not.toHaveAttribute('data-position', depart!)
  await actions(page).getByRole('button', { name: '暂停' }).click()
  await expect(status(page)).toHaveText('已暂停')
  const position = await truck.getAttribute('data-position')
  const clock = await page.getByTestId('sim-clock').textContent()
  await go(page, '智能调度')
  await expect(truck).toHaveAttribute('data-position', position!)
  await expect(page.getByRole('heading', { name: '调度车队' })).toBeVisible()
  await shot(page, info, 'fleet-paused')
  await page.reload()
  await expect(status(page)).toHaveText('已暂停')
  await expect(truck).toHaveAttribute('data-position', position!)
  await expect(page.getByTestId('sim-clock')).toHaveText(clock!)
  await shot(page, info, 'fleet-recovered')
  const log = await page.evaluate(() =>
    JSON.parse(sessionStorage.getItem('bike-simulation-fixture-v1-requests') || '[]') as FixtureRequest[])
  expect(log.filter(row => row.method === 'POST' && row.path === '/runs')).toHaveLength(1)
  expect(log.find(row => row.method === 'POST' && row.path === '/runs')?.body).toMatchObject({
    scenario_id: 'campus-class-day', params: { duration_min: 930 }, fixture_options: { auto_dispatch: true },
  })
  expect(log.some(row => row.method === 'POST' && row.path.endsWith('/dispatch'))).toBe(false)
})

test('v2 关闭 Mock 后使用真实 v2 API；校区素材可选复验', async ({ page }, info) => {
  await page.goto('http://127.0.0.1:15174/')
  await expect(status(page)).toHaveText('空闲')
  await expect(page.locator('.mock-controls')).toHaveCount(0)
  await expect(base(page)).toBeVisible()
  if (process.env.C_TEST_DATA_PROFILE === 'campus') {
    await expect(frame(page)).toContainText('© OpenStreetMap contributors')
    await expect(map(page)).not.toContainText('© OpenStreetMap contributors')
    await expect(map(page)).toHaveAttribute('data-labels', 'overview')
    await shot(page, info, 'campus-overview-labels')
    await zoomIn(page)
    await zoomIn(page)
    await expect(map(page)).toHaveAttribute('data-labels', 'detail')
    await expect(page.locator('.campus-detail-image')).toHaveCSS('opacity', '1')
    await shot(page, info, 'campus-detailed-labels')
    await page.getByRole('button', { name: '全图' }).click()
    await expect(map(page)).toHaveAttribute('data-labels', 'overview')
    await go(page, '仿真控制')
    await page.getByLabel('自动调度', { exact: true }).check()
    await go(page, '运营总览')
    await page.getByRole('combobox', { name: '运行场景' }).selectOption('campus-class-day')
    const starting = page.waitForRequest(request => request.method() === 'POST' && request.url().endsWith('/api/v1/v2/runs'))
    await actions(page).getByRole('button', { name: '开始仿真' }).click()
    expect((await starting).postDataJSON()).toMatchObject({
      scenario_id: 'campus-class-day', params: { duration_min: 930 }, options: { auto_dispatch: true } })
    await expect(status(page)).toHaveText('运行中')
    await expect(page.getByTestId('sim-clock')).toHaveText(/^07:/)
    await expect(page.locator('[data-fleet]')).toHaveCount(2)
    await expect(page.getByText('自动调度已开启', { exact: true })).toBeVisible()
    await actions(page).getByRole('button', { name: '暂停' }).click()
    await expect(status(page)).toHaveText('已暂停')
    const previous = await page.getByTestId('sim-clock').textContent()
    await page.reload()
    await expect(status(page)).toHaveText('已暂停')
    await expect(page.getByTestId('sim-clock')).toHaveText(previous!)
    await shot(page, info, 'campus-day-real-v2')
    await actions(page).getByRole('button', { name: '重置' }).click()
    await page.getByRole('button', { name: '舍弃并重置' }).click()
    await expect(status(page)).toHaveText('空闲')
  }
  await go(page, '仿真控制')
  await expect(page.getByLabel('自动调度', { exact: true })).toBeEnabled()
  await page.getByRole('button', { name: '合并已有场景' }).click()
  const dialog = page.getByRole('dialog', { name: '合并已有场景' })
  await expect(dialog).not.toContainText('当前后端尚未接入场景合并接口')
  await dialog.getByRole('checkbox', { name: /早课/ }).check()
  await dialog.getByRole('checkbox', { name: /午餐/ }).check()
  await dialog.getByRole('button', { name: '预览合并' }).click()
  await expect(dialog.getByRole('region', { name: '合并结果' })).toContainText('条有向 OD')
  await dialog.getByRole('button', { name: '取消' }).click()
  expect(await page.evaluate(() => sessionStorage.getItem('bike-simulation-fixture-v1'))).toBeNull()
  await shot(page, info, 'mock-off')
})
