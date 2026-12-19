export type LegendItem={color:string;label:string}
type Option={value:string;label:string}
type ThemeInfo={
  name:string
  detail:string
  source:string
  url:string
  period:string
  legend:readonly LegendItem[]
  options?:readonly Option[]
}

export const populationColors=['#f3e7b1','#f6c86a','#ed9146','#ce4c41','#84336c'] as const
export const urbanColors=['#f5d4af','#f0a66c','#d7594b','#941f45'] as const
export const ethnicityColors=['#eef4e8','#cadfbd','#91bf9f','#4e937f','#1e5d60'] as const

export const thematicBasemaps={
  buildings:{name:'城市建筑',detail:'城市放大后显示建筑轮廓，保留铁路和车站。',source:'OpenFreeMap · OpenStreetMap contributors',
    url:'https://openfreemap.org/',period:'在线更新 · Z13 起',legend:[{color:'#ac9291',label:'建筑轮廓'}]},
  landcover:{name:'土地覆盖',detail:'卫星分类的地表覆盖。',source:'ESA WorldCover',url:'https://esa-worldcover.org/en/data-access',
    period:'2021 · 约 10 米',legend:[
      {color:'#006400',label:'树木'},{color:'#ffbb22',label:'灌木'},{color:'#ffff4c',label:'草地'},{color:'#f096ff',label:'耕地'},
      {color:'#fa0000',label:'建成地表'},{color:'#b4b4b4',label:'裸地'},{color:'#f0f0f0',label:'冰雪'},
      {color:'#0064c8',label:'水体'},{color:'#0096a0',label:'湿地'},{color:'#00cf75',label:'红树林'},{color:'#fae6a0',label:'苔藓地衣'},
    ]},
  watersheds:{name:'河流与流域',detail:'主要河道与四级流域边界。',source:'HydroSHEDS · HydroRIVERS / HydroBASINS',
    url:'https://www.hydrosheds.org/products',period:'亚洲范围裁剪',legend:[{color:'#267ca5',label:'主要河道'},{color:'#64adad',label:'流域边界'}]},
  waterchange:{name:'水面变化',detail:'Landsat 观测到的地表水类型变化。',source:'EC JRC / Google · Global Surface Water',
    url:'https://global-surface-water.appspot.com/download',period:'1984–2024',legend:[
      {color:'#0000ff',label:'永久水面'},{color:'#22b14c',label:'新增永久水面'},{color:'#d1102d',label:'消失的永久水面'},
      {color:'#99d9ea',label:'季节性水面'},{color:'#b5e61d',label:'新增季节性水面'},{color:'#ffaec9',label:'消失的季节性水面'},
      {color:'#ff7f27',label:'永久转季节性'},{color:'#ffc90e',label:'季节性转永久'},
      {color:'#7f7f7f',label:'短暂永久水面'},{color:'#c3c3c3',label:'短暂季节性水面'},
    ]},
  contours:{name:'等高线与地势',detail:'由高程瓦片生成等高线，间距随缩放变化。',source:'Mapzen Terrain Tiles · AWS Open Data',
    url:'https://registry.opendata.aws/terrain-tiles/',period:'高程模型 · 等高线 Z8 起',legend:[{color:'#796c59',label:'高程等值线'},{color:'#4d4130',label:'主等高线'}]},
  population:{name:'常住人口密度',detail:'每平方公里常住人口估算。',source:'欧盟 JRC · GHS-POP R2023A',
    url:'https://human-settlement.emergency.copernicus.eu/download.php',period:'2020 · 区域预览',legend:
    ['1–9 人/km²','10–99 人/km²','100–999 人/km²','1,000–4,999 人/km²','≥5,000 人/km²'].map((label,i)=>({color:populationColors[i],label}))},
  urbanGrowth:{name:'城市扩张历史',detail:'各期格网中建筑占用的地表面积比例。',source:'欧盟 JRC · GHS-BUILT-S R2023A',
    url:'https://human-settlement.emergency.copernicus.eu/ghs_buS2023.php',period:'各期估算 · 区域预览',legend:
    ['1–9%','10–29%','30–59%','≥60%'].map((label,i)=>({color:urbanColors[i],label})),
    options:[2020,2010,2000,1990].map(year=>({value:String(year),label:year+' 年'}))},
  nightLights:{name:'夜间灯光',detail:'卫星观测合成的夜间灯光图。',source:'NASA Earthdata GIBS · VIIRS Black Marble',
    url:'https://blackmarble.gsfc.nasa.gov/',period:'2016 年合成影像',legend:[{color:'#e6cf9d',label:'可见夜间灯光'}]},
  dialects:{name:'汉语方言地点',detail:'Glottolog 记录的汉语变体参考地点。点击地名查看分类与来源。',source:'Glottolog CLDF',
    url:'https://glottolog.org/download',period:'语言地点资料',legend:[{color:'#156b7c',label:'语言参考点'},{color:'#a64b47',label:'方言参考点'}]},
  ethnicity:{name:'民族人口构成',detail:'按公开普查的省级汇总着色。点击省份查看人数和比例。',source:'国家统计局 · 中国人口普查年鉴',
    url:'https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/lefte.htm',period:'2020 年 · 省级统计',legend:
    ['<1%','1–4.9%','5–14.9%','15–39.9%','≥40%'].map((label,i)=>({color:ethnicityColors[i],label}))},
} satisfies Record<string,ThemeInfo>

export type ThematicTheme=keyof typeof thematicBasemaps

export function themeInfo(theme:string):ThemeInfo|undefined{
  return Object.hasOwn(thematicBasemaps,theme)?thematicBasemaps[theme as ThematicTheme]:undefined
}

export function thematicVariant(theme:ThematicTheme,choice:string){
  const options=themeInfo(theme)?.options
  return options?.find(option=>option.value===choice)?.value??options?.[0]?.value??''
}
