import type { ControlStep } from './operations-api'
export const emptyControlStep=():ControlStep=>({node_id:'',line_id:null,via_edge:null})

export function replaceAnchor(steps: ControlStep[], i: number, node_id: string): ControlStep[] {
  if (!steps[i] || steps[i].node_id === node_id) return steps
  return steps.map((step, index) => index > i ? emptyControlStep()
    : index === i ? {...emptyControlStep(),node_id}
    : index === i-1 ? {...step,via_edge:null} : step)
}

export function replaceLine(steps: ControlStep[], i: number, line: string): ControlStep[] {
  if (!steps[i] || i >= steps.length-1 || (steps[i].line_id ?? '') === line) return steps
  return steps.map((step,index) => index>i?emptyControlStep()
    : index===i ? {...step,line_id:line||null,via_edge:null} : step)
}

export function appendControlLeg(steps:ControlStep[]):ControlStep[]{
  if(steps.length>=18||!steps.at(-1)?.node_id)return steps
  return [...steps,emptyControlStep()]
}

// Only an entire-run draft may be preselected, and only for the original run.
export function corridorHandoff(runId: string, whole: boolean, key: string, currentRun: string): string {
  return runId && runId===currentRun && whole ? key : ''
}

export function parseStopRange(from: string, to: string, length: number): [number,number]|null {
  if (!/^\d+$/.test(from) || !/^\d+$/.test(to)) return null
  const start=Number(from),end=Number(to)
  return start<end && end<length ? [start,end] : null
}
