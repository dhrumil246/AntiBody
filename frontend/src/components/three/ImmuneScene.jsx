import { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { useTheme } from '../../lib/theme.js'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'

// The app is a cell. Requests stream into it, a bug shows up as pathogens on its membrane,
// and each swarm agent is an antibody that searches, docks, and binds (or is rejected).

const color = (hex) => new THREE.Color(hex)
// Custom shaders skip three's colour conversion, which turns teal nearly black on a light page.
const trueColour = (frag) => frag.replace(/}\s*$/, '#include <colorspace_fragment>\n}')
// Additive glow disappears on a light page, so the light palette is darker and blends normally.
const PALETTES = {
  dark: { TEAL: color('#5eead4'), CORAL: color('#fb7185'), GOOD: color('#4ade80'), WARN: color('#fbbf24'), DIM: color('#2a3b4e'), blending: THREE.AdditiveBlending, core: 0.55, wire: 0.1, dots: (frag) => frag },
  light: { TEAL: color('#0f9488'), CORAL: color('#d61f4c'), GOOD: color('#15803d'), WARN: color('#b45309'), DIM: color('#9fb3b6'), blending: THREE.NormalBlending, core: 0.2, wire: 0.22, dots: trueColour },
}

const CELL_R = 1.55
const PATHOGENS = 6
const AGENTS = 8

const INFECTED = new Set(['injected', 'detected', 'swarm', 'verified'])

function fibonacci(n, r = 1) {
  const pts = []
  const g = Math.PI * (3 - Math.sqrt(5))
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / (n - 1)) * 2
    const rad = Math.sqrt(1 - y * y)
    const th = g * i
    pts.push(new THREE.Vector3(Math.cos(th) * rad * r, y * r, Math.sin(th) * rad * r))
  }
  return pts
}

// ---- membrane -------------------------------------------------------------

const membraneVert = /* glsl */ `
uniform float uTime;
uniform float uInfect;
uniform float uPixel;
attribute float aSeed;
varying float vGlow;
varying float vInf;
void main() {
  vec3 p = position;
  float n = sin(p.x * 3.1 + uTime * 0.9 + aSeed * 6.0) * sin(p.y * 2.7 + uTime * 0.7) * sin(p.z * 3.3 + uTime * 1.1);
  float blot = 0.5 + 0.5 * sin(p.x * 2.3 + p.y * 3.1 - p.z * 1.7);
  float inf = smoothstep(0.0, 0.55, uInfect * 1.5 - blot * 0.8);
  float amp = 0.045 + inf * 0.16;
  float jitter = inf * 0.045 * sin(uTime * 15.0 + aSeed * 40.0);
  p += normalize(p) * (n * amp + jitter);
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = uPixel * (1.6 + aSeed * 2.6) * (6.5 / -mv.z) * (1.0 + inf * 0.35);
  vGlow = 0.5 + 0.5 * n;
  vInf = inf;
}`

const membraneFrag = /* glsl */ `
uniform vec3 uColorA;
uniform vec3 uColorB;
varying float vGlow;
varying float vInf;
void main() {
  float d = length(gl_PointCoord - 0.5);
  if (d > 0.5) discard;
  float a = smoothstep(0.5, 0.0, d);
  vec3 col = mix(uColorA, uColorB, vInf);
  gl_FragColor = vec4(col * (0.7 + vGlow * 0.9), a * (0.62 + vGlow * 0.38));
}`

function Membrane({ pal, infectRef, healthyColor }) {
  const { gl } = useThree()
  const geo = useMemo(() => {
    const pts = fibonacci(2600, CELL_R)
    const g = new THREE.BufferGeometry().setFromPoints(pts)
    const seeds = new Float32Array(pts.length)
    for (let i = 0; i < seeds.length; i++) seeds[i] = Math.random()
    g.setAttribute('aSeed', new THREE.BufferAttribute(seeds, 1))
    return g
  }, [])
  const mat = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: membraneVert,
        fragmentShader: pal.dots(membraneFrag),
        transparent: true,
        depthWrite: false,
        blending: pal.blending,
        uniforms: {
          uTime: { value: 0 },
          uInfect: { value: 0 },
          uPixel: { value: gl.getPixelRatio() * 2.2 },
          uColorA: { value: pal.TEAL.clone() },
          uColorB: { value: pal.CORAL.clone() },
        },
      }),
    [gl, pal],
  )
  useFrame((_, dt) => {
    mat.uniforms.uTime.value += dt
    mat.uniforms.uInfect.value = infectRef.current
    mat.uniforms.uColorA.value.lerp(healthyColor.current, 0.05)
  })
  return <points geometry={geo} material={mat} />
}

// ---- traffic streaming into the cell ----------------------------------------

const trafficVert = /* glsl */ `
uniform float uTime;
uniform float uPixel;
attribute vec3 aDir;
attribute float aPhase;
varying float vAlpha;
varying float vBad;
uniform float uFail;
void main() {
  float f = fract(aPhase + uTime * (0.16 + aPhase * 0.08));
  float r = mix(4.6, ${(CELL_R + 0.05).toFixed(2)}, f);
  vec3 p = aDir * r;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = uPixel * 2.6 * (6.0 / -mv.z);
  vAlpha = smoothstep(0.0, 0.2, f) * smoothstep(1.0, 0.85, f);
  vBad = step(fract(aPhase * 7.31), uFail);
}`

const trafficFrag = /* glsl */ `
uniform vec3 uGood;
uniform vec3 uBad;
varying float vAlpha;
varying float vBad;
void main() {
  float d = length(gl_PointCoord - 0.5);
  if (d > 0.5) discard;
  gl_FragColor = vec4(mix(uGood, uBad, vBad), smoothstep(0.5, 0.1, d) * vAlpha * 0.85);
}`

function Traffic({ pal, failRef }) {
  const { gl } = useThree()
  const geo = useMemo(() => {
    const n = 220
    const g = new THREE.BufferGeometry()
    const pos = new Float32Array(n * 3)
    const dir = new Float32Array(n * 3)
    const phase = new Float32Array(n)
    for (let i = 0; i < n; i++) {
      const v = new THREE.Vector3().randomDirection()
      dir.set([v.x, v.y, v.z], i * 3)
      phase[i] = Math.random()
    }
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3))
    g.setAttribute('aDir', new THREE.BufferAttribute(dir, 3))
    g.setAttribute('aPhase', new THREE.BufferAttribute(phase, 1))
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 5)
    return g
  }, [])
  const mat = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: trafficVert,
        fragmentShader: pal.dots(trafficFrag),
        transparent: true,
        depthWrite: false,
        blending: pal.blending,
        uniforms: {
          uTime: { value: 0 },
          uFail: { value: 0 },
          uPixel: { value: gl.getPixelRatio() * 2 },
          uGood: { value: pal.TEAL.clone() },
          uBad: { value: pal.CORAL.clone() },
        },
      }),
    [gl, pal],
  )
  useFrame((_, dt) => {
    mat.uniforms.uTime.value += dt
    mat.uniforms.uFail.value += (failRef.current - mat.uniforms.uFail.value) * 0.08
  })
  return <points geometry={geo} material={mat} frustumCulled={false} />
}

// ---- pathogens --------------------------------------------------------------

function pathogenGeometry() {
  const parts = [new THREE.IcosahedronGeometry(0.085, 1)]
  for (const d of fibonacci(16)) {
    const c = new THREE.ConeGeometry(0.022, 0.09, 5)
    c.translate(0, 0.11, 0)
    c.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), d))
    parts.push(c)
  }
  return mergeGeometries(parts.map((p) => (p.index ? p.toNonIndexed() : p)))
}

const PATHOGEN_DIRS = fibonacci(PATHOGENS + 2).slice(1, PATHOGENS + 1)

function Pathogens({ pal, presentRef }) {
  const geo = useMemo(pathogenGeometry, [])
  const mat = useMemo(
    () =>
      new THREE.MeshBasicMaterial({ color: pal.CORAL }),
    [],
  )
  const refs = useRef([])
  const scale = useRef(0)
  useFrame((state, dt) => {
    scale.current += (presentRef.current - scale.current) * Math.min(1, dt * 3.5)
    const t = state.clock.elapsedTime
    refs.current.forEach((m, i) => {
      if (!m) return
      const s = scale.current * (1 + 0.08 * Math.sin(t * 5 + i))
      m.scale.setScalar(Math.max(0.0001, s))
      m.rotation.x += dt * 0.7
      m.rotation.y += dt * 0.9
      m.visible = scale.current > 0.01
    })
  })
  return PATHOGEN_DIRS.map((d, i) => (
    <mesh
      key={i}
      ref={(el) => (refs.current[i] = el)}
      geometry={geo}
      material={mat}
      position={d.clone().multiplyScalar(CELL_R + 0.12)}
    />
  ))
}

// ---- antibodies ------------------------------------------------------------

function antibodyGeometry() {
  const arm = (angle) => {
    const g = new THREE.CylinderGeometry(0.014, 0.014, 0.2, 6)
    g.translate(0, 0.1, 0)
    g.rotateX(Math.PI / 2) // along +z
    g.rotateY(angle)
    return g
  }
  const stem = new THREE.CylinderGeometry(0.017, 0.017, 0.15, 6)
  stem.translate(0, -0.075, 0)
  stem.rotateX(Math.PI / 2)
  const tipA = new THREE.SphereGeometry(0.03, 8, 8)
  tipA.translate(Math.sin(0.72) * 0.2, 0, Math.cos(0.72) * 0.2)
  const tipB = new THREE.SphereGeometry(0.03, 8, 8)
  tipB.translate(-Math.sin(0.72) * 0.2, 0, Math.cos(0.72) * 0.2)
  const g = mergeGeometries([arm(0.72), arm(-0.72), stem, tipA, tipB].map((x) => (x.index ? x.toNonIndexed() : x)))
  g.scale(0.8, 0.8, 0.8)
  return g
}

function laneState(lane, stage, winner, name) {
  if (stage === 'swapped') return name === winner ? 'winner' : 'home'
  if (stage === 'unhealed') return 'rejected'
  if (!lane) return 'orbit'
  if (name === winner) return 'winner'
  if (lane.gated) return lane.passed ? 'winner' : 'rejected'
  if (lane.arrived) return lane.error ? 'rejected' : 'docking'
  if (stage === 'detected' || stage === 'swarm' || stage === 'verified') return 'searching'
  return 'orbit'
}

function Antibodies({ pal, live }) {
  const geo = useMemo(antibodyGeometry, [])
  const mats = useMemo(
    () =>
      Array.from(
        { length: AGENTS },
        () =>
          new THREE.MeshBasicMaterial({ color: pal.TEAL.clone(), transparent: true }),
      ),
    [],
  )
  const refs = useRef([])
  const tmp = useMemo(() => new THREE.Vector3(), [])
  const look = useMemo(() => new THREE.Vector3(), [])

  useFrame((state, dt) => {
    const { stage, lanes, winner } = live.current
    const t = state.clock.elapsedTime
    const k = Math.min(1, dt * 2.4)
    refs.current.forEach((m, i) => {
      if (!m) return
      const name = `agent-${i + 1}`
      const st = laneState(lanes?.[name], stage, winner, name)
      const target = PATHOGEN_DIRS[i % PATHOGENS]
      const a = t * 0.32 + (i / AGENTS) * Math.PI * 2
      const tilt = ((i % 4) - 1.5) * 0.42
      const orbitR = st === 'home' ? 2.25 : st === 'rejected' ? 3.35 : 2.75
      const orbit = tmp.set(Math.cos(a) * orbitR, Math.sin(a) * orbitR * Math.sin(tilt), Math.sin(a) * orbitR * Math.cos(tilt))
      let dest = orbit
      if (st === 'searching') {
        dest = target.clone().multiplyScalar(2.15 + 0.18 * Math.sin(t * 2.2 + i))
        dest.x += Math.sin(t * 1.7 + i * 3) * 0.25
        dest.y += Math.cos(t * 1.3 + i * 2) * 0.25
      } else if (st === 'docking') {
        dest = target.clone().multiplyScalar(CELL_R + 0.5)
      } else if (st === 'winner' && stage !== 'swapped') {
        dest = target.clone().multiplyScalar(CELL_R + 0.36)
      }
      m.position.lerp(dest, k)
      look.copy(st === 'orbit' || st === 'home' || st === 'rejected' ? m.position.clone().multiplyScalar(2) : target.clone().multiplyScalar(CELL_R))
      m.lookAt(look)
      const mat = mats[i]
      const col =
        st === 'winner' ? pal.GOOD : st === 'rejected' ? (stage === 'unhealed' ? pal.CORAL : pal.DIM) : st === 'docking' ? pal.WARN : st === 'home' ? pal.GOOD : pal.TEAL
      mat.color.lerp(col, 0.08)
      const targetOpacity = st === 'rejected' ? 0.35 : 1
      mat.opacity += (targetOpacity - mat.opacity) * 0.08
      const s = st === 'winner' ? 1.35 : 1
      m.scale.setScalar(m.scale.x + (s - m.scale.x) * 0.1)
    })
  })
  return mats.map((mat, i) => (
    <mesh
      key={i}
      ref={(el) => (refs.current[i] = el)}
      geometry={geo}
      material={mat}
      position={[Math.cos(i) * 2.7, 0, Math.sin(i) * 2.7]}
    />
  ))
}

// ---- shockwave on detection and heal ------------------------------------------

function Shockwave({ pal, pulseRef }) {
  const ref = useRef()
  const mat = useMemo(
    () =>
      new THREE.MeshBasicMaterial({
        color: pal.GOOD,
        transparent: true,
        opacity: 0,
        side: THREE.DoubleSide,
        blending: pal.blending,
        depthWrite: false,
      }),
    [],
  )
  const geo = useMemo(() => new THREE.RingGeometry(0.96, 1, 96), [])
  const life = useRef(1)
  const lastId = useRef(0)
  useFrame((state, dt) => {
    const p = pulseRef.current
    if (p.id !== lastId.current) {
      lastId.current = p.id
      life.current = 0
      mat.color.copy(p.color)
    }
    life.current = Math.min(1, life.current + dt * 0.75)
    const e = 1 - Math.pow(1 - life.current, 3)
    if (ref.current) {
      ref.current.scale.setScalar(CELL_R + e * 3.2)
      ref.current.quaternion.copy(state.camera.quaternion)
    }
    mat.opacity = (1 - life.current) * 0.85
  })
  return <mesh ref={ref} geometry={geo} material={mat} />
}

// ---- core glow -------------------------------------------------------------

function glowTexture() {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const g = c.getContext('2d')
  const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64)
  grd.addColorStop(0, 'rgba(255,255,255,0.9)')
  grd.addColorStop(0.25, 'rgba(255,255,255,0.35)')
  grd.addColorStop(1, 'rgba(255,255,255,0)')
  g.fillStyle = grd
  g.fillRect(0, 0, 128, 128)
  return new THREE.CanvasTexture(c)
}

function Core({ pal, infectRef, healthyColor }) {
  const tex = useMemo(glowTexture, [])
  const mat = useMemo(
    () =>
      new THREE.SpriteMaterial({
        map: tex,
        color: pal.TEAL,
        transparent: true,
        blending: pal.blending,
        depthWrite: false,
        opacity: pal.core,
      }),
    [tex, pal],
  )
  const wire = useRef()
  const col = useMemo(() => new THREE.Color(), [])
  useFrame((state, dt) => {
    col.copy(healthyColor.current).lerp(pal.CORAL, infectRef.current)
    mat.color.lerp(col, 0.1)
    if (wire.current) {
      wire.current.rotation.y += dt * 0.12
      wire.current.rotation.x += dt * 0.05
      wire.current.material.color.lerp(col, 0.1)
    }
  })
  return (
    <>
      <sprite material={mat} scale={[3.4, 3.4, 1]} />
      <lineSegments ref={wire}>
        <edgesGeometry args={[new THREE.IcosahedronGeometry(CELL_R * 0.62, 1)]} />
        <lineBasicMaterial color={pal.TEAL} transparent opacity={pal.wire} />
      </lineSegments>
    </>
  )
}

// ---- rig -------------------------------------------------------------------

function Rig({ live, interactive, children }) {
  const group = useRef()
  const pointer = useRef({ x: 0, y: 0 })
  useEffect(() => {
    if (!interactive) return
    const onMove = (e) => {
      pointer.current.x = (e.clientX / window.innerWidth) * 2 - 1
      pointer.current.y = (e.clientY / window.innerHeight) * 2 - 1
    }
    window.addEventListener('pointermove', onMove)
    return () => window.removeEventListener('pointermove', onMove)
  }, [interactive])
  useFrame((_, dt) => {
    const g = group.current
    if (!g) return
    const spin = live.current.reduce ? 0.02 : 0.1
    g.rotation.y += dt * spin
    const tx = pointer.current.y * 0.25
    g.rotation.x += (tx - g.rotation.x) * 0.04
    g.position.x += (pointer.current.x * 0.15 - g.position.x) * 0.04
  })
  return <group ref={group}>{children}</group>
}

function Scene({ pal, live, interactive }) {
  const infectRef = useRef(0)
  const failRef = useRef(0)
  const presentRef = useRef(0)
  const healthyColor = useRef(pal.TEAL.clone())
  const pulseRef = useRef({ id: 0, color: pal.GOOD })
  const prevStage = useRef('idle')

  useFrame((_, dt) => {
    const { stage, alert } = live.current
    const infected = INFECTED.has(stage) || alert
    const k = Math.min(1, dt * 1.6)
    infectRef.current += ((infected ? 1 : 0) - infectRef.current) * k
    failRef.current = infected ? 0.55 : 0
    presentRef.current = infected ? 1 : 0
    const healthy = stage === 'swapped' ? pal.GOOD : pal.TEAL
    healthyColor.current.lerp(healthy, 0.02)
    if (stage !== prevStage.current) {
      if (stage === 'swapped') pulseRef.current = { id: pulseRef.current.id + 1, color: pal.GOOD }
      if (stage === 'detected') pulseRef.current = { id: pulseRef.current.id + 1, color: pal.CORAL }
      if (stage === 'injected' || stage === 'idle') healthyColor.current.copy(pal.TEAL)
      prevStage.current = stage
    }
  })

  return (
    <Rig live={live} interactive={interactive}>
      <ambientLight intensity={0.5} />
      <pointLight position={[3, 3, 4]} intensity={30} color="#bff7ee" />
      <pointLight position={[-4, -2, -3]} intensity={12} color="#5eead4" />
      <Core pal={pal} infectRef={infectRef} healthyColor={healthyColor} />
      <Membrane pal={pal} infectRef={infectRef} healthyColor={healthyColor} />
      <Traffic pal={pal} failRef={failRef} />
      <Pathogens pal={pal} presentRef={presentRef} />
      <Antibodies pal={pal} live={live} />
      <Shockwave pal={pal} pulseRef={pulseRef} />
    </Rig>
  )
}

/**
 * stage: theater stage ('idle' | 'injected' | 'detected' | 'swarm' | 'verified' | 'swapped' | 'unhealed' | 'error')
 * lanes / winner: from the theater state. alert: force the infected look (hero, from live error rate).
 */
export default function ImmuneScene({ stage = 'idle', lanes = {}, winner = null, alert = false, interactive = false, distance = 6.4, className = '' }) {
  const theme = useTheme()
  const wrap = useRef(null)
  const [visible, setVisible] = useState(true)
  const reduce = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
  const live = useRef({ stage, lanes, winner, alert, reduce })
  live.current = { stage, lanes, winner, alert, reduce }

  useEffect(() => {
    const el = wrap.current
    if (!el || !('IntersectionObserver' in window)) return
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting), { rootMargin: '120px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])

  return (
    <div ref={wrap} className={className} aria-hidden="true">
      <Canvas
        frameloop={visible ? 'always' : 'never'}
        dpr={[1, 1.75]}
        camera={{ position: [0, 0.3, distance], fov: 40 }}
        gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
      >
        <Scene key={theme} pal={PALETTES[theme]} live={live} interactive={interactive} />
      </Canvas>
    </div>
  )
}
