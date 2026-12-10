// Il corpo: un fluido nero raymarchato (metaball SDF), guidato da stato e volume.

const VERT = `attribute vec2 p; void main(){ gl_Position = vec4(p,0.,1.); }`;

const FRAG = `
precision highp float;
uniform vec2 uRes; uniform float uTime, uLevel, uState, uMic, uGlitch; uniform vec3 uBands;

float smin(float a, float b, float k){ float h = max(k-abs(a-b),0.)/k; return min(a,b) - h*h*k*.25; }
float hash(vec3 p){ p = fract(p*.3183099+.1); p*=17.; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
float noise(vec3 x){ vec3 i=floor(x), f=fract(x); f=f*f*(3.-2.*f);
  return mix(mix(mix(hash(i),hash(i+vec3(1,0,0)),f.x),mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z); }

// uState: 0 idle, 0.7 thinking, 1 listening, 2 speaking (interpolato)
float map(vec3 p){
  float spread = mix(.55, .22, smoothstep(.5,1.,uState));            // ascolta: si contrae
  spread = mix(spread, .6 + uLevel*.18, smoothstep(1.2,2.,uState)); // parla: si espande
  float speed = mix(.25, .5, smoothstep(0.,1.,uState)) + uLevel*1.2;
  float t = uTime*speed;
  float k = mix(.55, .75, smoothstep(1.,2.,uState));
  float d = 1e3;
  for(int i=0;i<6;i++){
    float fi = float(i);
    vec3 c = vec3(sin(t*(.7+fi*.13)+fi*2.1), cos(t*(.5+fi*.17)+fi*1.3), sin(t*(.6+fi*.11)+fi*.7))*spread;
    float b = i<2 ? uBands.x : (i<4 ? uBands.y : uBands.z);
    float r = .34 + .08*sin(fi*3.1+t) + b*.16*smoothstep(.8,2.,uState);
    d = smin(d, length(p-c)-r, k);
  }
  float wob = noise(p*3.2 + uTime*(.35+uLevel*1.5)) - .5;            // micromovimenti, sempre vivo
  float tic = (noise(p*11. + floor(uTime*24.)) - .5) * uGlitch * .22;  // la voce s'inceppa: il corpo sussulta
  return d + wob*(.05 + uLevel*.16 + uMic*.06) + tic;
}

vec3 normalAt(vec3 p){ vec2 e=vec2(.004,0.);
  return normalize(vec3(map(p+e.xyy)-map(p-e.xyy), map(p+e.yxy)-map(p-e.yxy), map(p+e.yyx)-map(p-e.yyx))); }

void main(){
  vec2 uv = (gl_FragCoord.xy - .5*uRes) / min(uRes.x,uRes.y);
  // strappo digitale a bande durante il "nodo"
  float band = step(.6, fract(sin(floor(uv.y*28. + floor(uTime*30.))*91.7)*437.1));
  uv.x += uGlitch * band * .05 * sign(sin(uTime*97.));
  vec3 ro = vec3(0.,0.,3.2), rd = normalize(vec3(uv*1.15,-1.5));
  float t = 0.; bool hit=false; vec3 p;
  for(int i=0;i<64;i++){ p=ro+rd*t; float d=map(p); if(d<.002){hit=true;break;} t+=d*.9; if(t>7.)break; }
  vec3 col = vec3(.035,.035,.045) + .03*smoothstep(1.2,0.,length(uv));
  if(hit){
    vec3 n = normalAt(p);
    float fres = pow(1.-max(dot(n,-rd),0.),3.);
    vec3 l = normalize(vec3(-.5,.8,.6));
    float spec = pow(max(dot(reflect(rd,n),l),0.),60.);
    col = vec3(.005) + fres*vec3(.14,.15,.2)*(.6+uLevel) + spec*.55 + smoothstep(.2,1.,n.y*.5+.5)*.07;
  } else {
    col += vec3(.02,.02,.03)*uLevel;
  }
  gl_FragColor = vec4(col,1.);
}`;

const TARGET = { idle: 0, thinking: 0.7, listening: 1, speaking: 2 };

// read() -> { state, ai, mic, bands }
export function startBlob(canvas, read) {
  const gl = canvas.getContext('webgl', { antialias: true });
  if (!gl) return;
  const sh = (type, src) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(s));
    return s;
  };
  const prog = gl.createProgram();
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT));
  gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
  gl.linkProgram(prog); gl.useProgram(prog);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, 'p');
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const U = (n) => gl.getUniformLocation(prog, n);
  const u = { res: U('uRes'), time: U('uTime'), level: U('uLevel'), state: U('uState'), mic: U('uMic'), bands: U('uBands'), glitch: U('uGlitch') };

  let scale = Math.min(window.devicePixelRatio || 1, 1.5);
  const resize = () => {
    canvas.width = Math.floor(canvas.clientWidth * scale);
    canvas.height = Math.floor(canvas.clientHeight * scale);
    gl.viewport(0, 0, canvas.width, canvas.height);
  };
  resize();
  addEventListener('resize', resize);

  let st = 0, lvl = 0, last = performance.now(), slow = 0.016;
  const t0 = last;
  const frame = (now) => {
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    slow = slow * 0.95 + dt * 0.05;                       // risoluzione dinamica su GPU deboli
    if (slow > 0.032 && scale > 0.5) { scale *= 0.85; resize(); slow = 0.016; }

    const r = read();
    st += ((TARGET[r.state] ?? 0) - st) * (1 - Math.exp(-dt / 0.3));
    const raw = r.state === 'speaking' ? r.ai : r.state === 'listening' ? r.mic : 0.05;
    lvl += (raw - lvl) * (1 - Math.exp(-dt / 0.08));

    gl.uniform2f(u.res, canvas.width, canvas.height);
    gl.uniform1f(u.time, (now - t0) / 1000);
    gl.uniform1f(u.level, lvl);
    gl.uniform1f(u.state, st);
    gl.uniform1f(u.mic, r.mic);
    gl.uniform3f(u.bands, ...r.bands);
    gl.uniform1f(u.glitch, r.glitch || 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
