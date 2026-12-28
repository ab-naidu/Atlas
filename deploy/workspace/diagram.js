// This illustrative assembly is reserved for the exact built-in pipe schedule.
// Labels are fixed examples. Highlight and computed dimensions come from the response.
export function pipeline(rows) {
  const gradient = (id, stops) => `<linearGradient id="${id}" x2="0" y2="1">${stops.map(([pos,color]) =>
    `<stop offset="${pos}" stop-color="${color}"/>`).join('')}</linearGradient>`
  const defs = gradient('steel', [[0,'#6d9aa8'],[.08,'#b8dadd'],[.16,'#effafb'],[.25,'#bdd8da'],
    [.43,'#80abb5'],[.67,'#477585'],[.87,'#295061'],[1,'#69939e']]) +
    gradient('brass', [[0,'#c57426'],[.12,'#ffe2a3'],[.19,'#fff1d2'],[.28,'#ffcf84'],
    [.51,'#e89b3d'],[.77,'#b56118'],[.9,'#8d4610'],[1,'#eaae61']]) +
    gradient('collar', [[0,'#e4fffe'],[.22,'#b6d5d9'],[.53,'#739fa9'],[.84,'#274853'],[1,'#83b5b9']]) +
    gradient('hole', [[0,'#061c28'],[.7,'#173441'],[1,'#6d949c']])
  function barrel(x, end, radius, fill) {
    return `<path d="M${x} ${-radius}H${end}a13 ${radius} 0 0 0 0 ${2*radius}H${x}a13 ${radius} 0 0 1 0 ${-2*radius}Z" fill="url(#${fill})"/>`
  }
  function flange(x, last) {
    let bolts = ''
    for(let i=0; i<12; i++) {
      const a = Math.PI * (i+.5)/6
      bolts += `<ellipse cx="${x+7+11*Math.cos(a)}" cy="${40*Math.sin(a)}" rx="1.3" ry="3" fill="#12313b" stroke-width=".7"/>`
    }
    return barrel(x-9,x+7,46,'collar') +
      `<ellipse cx="${x+7}" rx="13" ry="46" fill="#7398a2"/>
      <ellipse cx="${x+7}" rx="9.6" ry="33" fill="${last?'url(#hole)':'#274c58'}"/>
      <path d="M${x-2} -46a13 46 0 0 0 0 92" fill="none" stroke="#274652" stroke-width="3"/>
      <path d="M${x+2} -46a13 46 0 0 0 0 92" fill="none"/>${bolts}`
  }
  let pipes = flange(64,false), dims = ''
  for (let i=0; i<4; i++) {
    const x = 64 + 158*i
    const alert = rows[i].status === 'mismatch'
    const color = alert ? '#ffc36f' : '#a2eddd'
    pipes += barrel(x+7,x+149,31,alert?'brass':'steel') +
      `<path d="M${x-2} -21h139M${x-3} 20h140" stroke="#effffb" opacity=".6"/>` +
      flange(x+158,i===3)
    dims += `<g fill="${color}" text-anchor="middle" font-family="Consolas,monospace">
      <text x="${x+79}" y="27" font-size="18" font-weight="bold">P-0${i+1}</text>
      <text x="${x+79}" y="192" font-size="17">${Number(rows[i].expected)/100} m</text>
      <path d="M${x+79} 36V${60-i*6}M${x} 159v15m0-8h158m0-7v15" fill="none" stroke="${color}"/>
      <path d="M${x} 166l10-3v6z M${x+158} 166l-10-3v6z"/>
    </g>`
  }
  return `<svg class="pipe" role="img" aria-label="Four schedule groups with recomputed lengths. Schematic, not to scale." viewBox="0 0 760 207">
    <defs>${defs}</defs>${dims}
    <g transform="translate(0 96) rotate(-2.2 380 0)">
    <path d="M12 0H748" stroke="#8abdb9" stroke-dasharray="12 5 2 5"/>
    <g stroke="#e1f2ef" stroke-width="1">${pipes}</g></g></svg>`
}
