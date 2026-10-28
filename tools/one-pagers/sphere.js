// The voice agent sphere, still: the shader and gradient of site/src/components/v2/call/Sphere.tsx
// (origin/main), copied verbatim; only the React and animation loop are left out.
const VERT = `
attribute vec2 aPos;
varying vec2 vUv;
void main() { vUv = aPos * .5 + .5; gl_Position = vec4(aPos, 0., 1.); }
`;
const FRAG = `
precision highp float;
varying vec2 vUv;
uniform sampler2D uTex;
uniform float uTime;   // idle clock
uniform vec4 uCum;     // forward-only audio clocks: x swirl, y wobble, z rings
uniform float uLevel;  // agent loudness, smoothed
uniform float uInput;  // visitor (microphone) loudness, smoothed
uniform float uEdge;   // anti-alias width in uv units
uniform float uClean;  // 1 = the clean ball: wider, gentler swirl

float random(vec2 st) { return fract(sin(dot(st, vec2(12.9898, 78.233))) * 43758.5453123); }
float noise(vec2 st) {
  vec2 i = floor(st); vec2 f = fract(st);
  float a = random(i), b = random(i + vec2(1., 0.)), c = random(i + vec2(0., 1.)), d = random(i + vec2(1., 1.));
  vec2 u = f * f * (3. - 2. * f);
  return mix(a, b, u.x) + (c - a) * u.y * (1. - u.x) + (d - b) * u.x * u.y;
}
float fbm(vec2 st) {
  float v = 0., a = .5;
  mat2 rot = mat2(cos(.5), sin(.5), -sin(.5), cos(.5));
  for (int i = 0; i < 4; i++) { v += a * noise(st); st = rot * st * 2. + vec2(100.); a *= .5; }
  return v;
}
vec3 mod289(vec3 x) { return x - floor(x * (1. / 289.)) * 289.; }
vec4 mod289(vec4 x) { return x - floor(x * (1. / 289.)) * 289.; }
vec4 permute(vec4 x) { return mod289(((x * 34.) + 1.) * x); }
vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - .85373472095314 * r; }
float snoise(vec3 v) {
  const vec2 C = vec2(1. / 6., 1. / 3.); const vec4 D = vec4(0., .5, 1., 2.);
  vec3 i = floor(v + dot(v, C.yyy)); vec3 x0 = v - i + dot(i, C.xxx);
  vec3 g = step(x0.yzx, x0.xyz); vec3 l = 1. - g;
  vec3 i1 = min(g.xyz, l.zxy); vec3 i2 = max(g.xyz, l.zxy);
  vec3 x1 = x0 - i1 + C.xxx; vec3 x2 = x0 - i2 + C.yyy; vec3 x3 = x0 - D.yyy;
  i = mod289(i);
  vec4 p = permute(permute(permute(i.z + vec4(0., i1.z, i2.z, 1.)) + i.y + vec4(0., i1.y, i2.y, 1.)) + i.x + vec4(0., i1.x, i2.x, 1.));
  float n_ = .142857142857; vec3 ns = n_ * D.wyz - D.xzx;
  vec4 j = p - 49. * floor(p * ns.z * ns.z);
  vec4 x_ = floor(j * ns.z); vec4 y_ = floor(j - 7. * x_);
  vec4 x = x_ * ns.x + ns.yyyy; vec4 y = y_ * ns.x + ns.yyyy; vec4 h = 1. - abs(x) - abs(y);
  vec4 b0 = vec4(x.xy, y.xy); vec4 b1 = vec4(x.zw, y.zw);
  vec4 s0 = floor(b0) * 2. + 1.; vec4 s1 = floor(b1) * 2. + 1.; vec4 sh = -step(h, vec4(0.));
  vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy; vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
  vec3 p0 = vec3(a0.xy, h.x); vec3 p1 = vec3(a0.zw, h.y); vec3 p2 = vec3(a1.xy, h.z); vec3 p3 = vec3(a1.zw, h.w);
  vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
  p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
  vec4 m = max(.6 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.); m = m * m;
  return 42. * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
}

void main() {
  vec2 uv = vec2(1. - vUv.x, vUv.y);
  vec2 p = (uv - .5) * 2.;
  float rad = length(p);

  // Ball shape: squeeze the flat image toward the edge.
  float d = pow(sqrt(1. - clamp(dot(p, p), 0., 1.)), 1.1);
  vec2 n = p;
  vec2 s = p / ((d + 1.) / .9);
  uv = (s + 1.) * .5;

  // Swirl: noise warped twice (q -> r -> f).
  float t2 = uTime * 2.25 + uCum.x * .25;
  vec2 fu = uv * mix(3.25, 1.9, uClean);
  vec2 q = vec2(fbm(fu), fbm(fu + vec2(1.)));
  vec2 r = vec2(fbm(fu + q + vec2(91.3, .55) + .15 * t2), fbm(fu + q - vec2(45.33, 1.2) + .126 * t2));
  float f = fbm(fu + r);
  float ff = mix(.8, .66, clamp(f * f * 2.75, 0., 1.));
  ff = mix(ff, 0., clamp(length(q), 0., 1.));
  ff = mix(ff, 1., clamp(length(r.x), 0., 1.));

  // Wobble: two slow simplex fields.
  vec2 wob = vec2(
    snoise(vec3(vUv * .65, uTime * .125 + uCum.y * .1)),
    snoise(vec3(vUv * .65 + 54., uTime * .25 + uCum.y * .05))
  ) * (1. + uLevel * .25);

  // Rings from the centre while the voice is heard.
  float pd = mod(rad - uTime * .25 - uCum.z * .15, 1.);
  float pulse = smoothstep(0., .15, pd) - smoothstep(.15, .3, pd);
  pulse *= clamp(rad * 1.4, 0., 1.) * uLevel;

  uv += n * (ff - .5) * (.65 + uLevel * .25) * mix(1., .6, uClean);
  uv += wob * mix(.15, .1, uClean);
  uv += normalize(p + 1e-5) * pulse * .018;

  vec3 col = texture2D(uTex, clamp(uv, 0., 1.)).rgb;

  // Rim highlight: a pale sweep around the edge, only with sound.
  float ang = atan(p.y, p.x);
  float rt = -uTime * .5 - uCum.z * .2;
  float n0 = snoise(vec3(p * .65, rt * .5)) * .5 + .5;
  float cl = cos(ang + rt * 2.) * .5 + .5;
  cl *= smoothstep(1., mix(.25, 1., n0 * .5), rad * .75) * pow(smoothstep(.25, mix(.25, 1., n0 * .75), rad * .75), 2.);
  cl = clamp(pow(cl * min(max(uLevel, uInput * .8) * 4., 1.), 3.), 0., 1.);
  col += vec3(.86, .93, 1.) * (cl * .25 + pulse * .07);

  col *= 1.06;
  // Soft falloff into the edge, then an anti-aliased circle.
  col *= mix(1., .82, smoothstep(.72, 1., rad));
  float a = 1. - smoothstep(1. - uEdge, 1., rad);
  gl_FragColor = vec4(clamp(col, 0., 1.) * a, a);
}
`;
function paintGradient(size, clean = false) {
  const c = document.createElement('canvas');
  c.width = c.height = size;
  const g = c.getContext('2d');
  g.fillStyle = '#0F3170';
  g.fillRect(0, 0, size, size);
  const blob = (x, y, r, color) => {
    const gr = g.createRadialGradient(x * size, y * size, 0, x * size, y * size, r * size);
    gr.addColorStop(0, color);
    gr.addColorStop(1, color.replace(/[\d.]+\)$/, '0)'));
    g.fillStyle = gr;
    g.fillRect(0, 0, size, size);
  };
  blob(0.74, 0.84, 0.62, 'rgba(6, 18, 46, 0.95)'); // deep navy shadow
  blob(0.12, 0.72, 0.42, 'rgba(8, 24, 60, 0.85)');
  blob(0.6, 0.5, 0.46, 'rgba(19, 120, 230, 0.95)'); // --accent
  blob(0.34, 0.44, 0.34, 'rgba(74, 156, 255, 0.8)');
  blob(0.32, 0.2, 0.28, 'rgba(201, 225, 247, 0.9)'); // ice blue (agent marble)
  blob(0.52, 0.12, 0.14, 'rgba(236, 245, 253, 0.6)');
  if (clean) blob(0.82, 0.32, 0.12, 'rgba(255, 190, 120, 0.75)'); // the lamp's warm glint
  // Blur where the browser supports canvas filters (the blobs are soft already).
  // The base colour goes down first so the blur never pulls dark into the edges.
  if ('filter' in g) {
    const b = document.createElement('canvas');
    b.width = b.height = size;
    const bg = b.getContext('2d');
    bg.fillStyle = '#0F3170';
    bg.fillRect(0, 0, size, size);
    const m = size / 12;
    bg.filter = `blur(${Math.round(size / 24)}px)`;
    bg.drawImage(c, -m, -m, size + 2 * m, size + 2 * m);
    return b;
  }
  return c;
}

// Draws one frame into canvas (its width/height = pixels). t = the idle clock, level = loudness (rings).
function drawSphere(canvas, { clean = true, t = 7.3, level = 0 } = {}) {
  const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false, preserveDrawingBuffer: true });
  if (!gl) return false;
  const sh = (type, src) => { const x = gl.createShader(type); gl.shaderSource(x, src); gl.compileShader(x); return x; };
  const prog = gl.createProgram();
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
  gl.linkProgram(prog); if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return false;
  gl.useProgram(prog);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const aPos = gl.getAttribLocation(prog, "aPos"); gl.enableVertexAttribArray(aPos); gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, paintGradient(1024, clean));
  gl.viewport(0, 0, canvas.width, canvas.height);
  const u = (n) => gl.getUniformLocation(prog, n);
  gl.uniform1f(u("uClean"), clean ? 1 : 0); gl.uniform1f(u("uEdge"), Math.min(0.05, 3 / canvas.width));
  gl.uniform1f(u("uTime"), t); gl.uniform4f(u("uCum"), 0, 0, 0, 0); gl.uniform1f(u("uLevel"), level); gl.uniform1f(u("uInput"), 0);
  gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  return true;
}
