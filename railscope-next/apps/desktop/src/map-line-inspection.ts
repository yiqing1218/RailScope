import type {Entity, Inspection, Summary} from './api'

export function mapLineCandidates(entity: Entity): Summary[] {
  if (entity.kind !== 'rail' && entity.kind !== 'metro') return []
  const members = [...new Map(entity.memberships.filter(line => line.kind === 'line' && line.class !== 'train')
    .map(line => [line.id, line])).values()]
  const physical = members.filter(line => line.class === 'railway')
  if (physical.length) return physical
  if (members.length) return members
  return entity.map_line_reference?.line.kind === 'line' ? [entity.map_line_reference.line] : []
}

export async function mapLineInspection(
  picked: Inspection,
  inspect: (id: string) => Promise<Inspection>,
): Promise<Inspection> {
  const candidates = mapLineCandidates(picked.entity)
  if (!candidates.length || (candidates.length > 1 && picked.entity.kind !== 'metro')) return picked
  try {
    const line = await inspect(candidates[0].id)
    if (line.entity.kind !== 'line' || line.entity.id !== candidates[0].id) return picked
    const sameLine = new Set([line.entity.id, ...(line.map_service_group ?? []).map(item => item.id)])
    return candidates.every(item => sameLine.has(item.id)) ? line : picked
  } catch {
    // The clicked object still exists; do not hide its detail if its parent is unavailable.
    return picked
  }
}
