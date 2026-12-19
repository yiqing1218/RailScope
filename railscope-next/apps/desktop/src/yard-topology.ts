import type {LayoutObject,StationLayout} from './api'

const trackKinds=new Set(['main','track','yard','siding','spur','crossover'])

export function yardTopology(layout:StationLayout){
  const tracks=layout.objects.filter(item=>trackKinds.has(item.kind)&&item.mode===layout.mode
    &&item.from_node&&item.to_node&&item.status==='operating')
  const byId=new Map(tracks.map(item=>[item.id,item]))
  const incident=new Map<string,LayoutObject[]>()
  const membership=new Map<string,Set<string>>()
  for(const [id,line] of Object.entries(layout.lines))for(const edge of line.edges){
    if(!byId.has(edge))continue
    const owners=membership.get(edge)??new Set<string>()
    owners.add(id)
    membership.set(edge,owners)
  }
  for(const track of tracks)for(const node of new Set([track.from_node!,track.to_node!])){
    const connected=incident.get(node)??[]
    connected.push(track)
    incident.set(node,connected)
  }
  const groups=Object.entries(layout.lines).map(([id,line])=>({
    id,name:line.name,source:line.source_ref,
    main:line.edges.filter(edge=>byId.get(edge)?.kind==='main'),
    related:line.edges.filter(edge=>byId.has(edge)&&byId.get(edge)?.kind!=='main'),
    branches:[] as string[],junctions:new Set<string>(),
  }))
  const byLine=new Map(groups.map(group=>[group.id,group]))
  const isBranch=(track:LayoutObject)=>!membership.has(track.id)&&track.kind!=='main'&&track.kind!=='crossover'
  const visited=new Set<string>()
  const unassigned:string[]=[]
  for(const track of tracks){
    if(visited.has(track.id)||!isBranch(track))continue
    const component=[track]
    const owners=new Set<string>()
    visited.add(track.id)
    for(const item of component)for(const node of [item.from_node!,item.to_node!]){
      for(const neighbor of incident.get(node)??[]){
        if(isBranch(neighbor)&&!visited.has(neighbor.id)){
          visited.add(neighbor.id)
          component.push(neighbor)
        }
        for(const line of membership.get(neighbor.id)??[])owners.add(line)
      }
    }
    const group=owners.size===1?byLine.get([...owners][0]):undefined
    const destination=group?.branches??unassigned
    for(const item of component)destination.push(item.id)
  }
  const junctions=[...incident].filter(([,edges])=>edges.length>2)
  for(const [node,edges] of junctions)for(const edge of edges)for(const owner of membership.get(edge.id)??[]){
    byLine.get(owner)?.junctions.add(node)
  }
  return {groups:groups.filter(group=>group.main.length+group.related.length+group.branches.length>0),
    junctions:junctions.map(([node])=>node),
    unassigned,
    crossovers:tracks.filter(track=>track.kind==='crossover').map(track=>track.id),
    platforms:layout.objects.filter(object=>object.kind==='platform'&&(object.mode==null||object.mode===layout.mode)).map(item=>item.id)}
}
