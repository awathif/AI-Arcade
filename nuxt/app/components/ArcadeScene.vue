<template>
  <div ref="host" class="scene-host" :class="`scene-${theme}`" aria-label="Interactive three dimensional game scene">
    <canvas ref="canvas" />
    <div class="scene-label"><span class="scene-orb"></span>{{ labels[theme] }} <small>DRAG TO LOOK</small></div>
  </div>
</template>
<script setup lang="ts">
import * as THREE from 'three'
const props = defineProps<{ theme: 'mystery' | 'kitchen' | 'quiz' }>()
const host = ref<HTMLElement | null>(null)
const canvas = ref<HTMLCanvasElement | null>(null)
const labels = { mystery: 'THE MANOR · 3D', kitchen: 'THE TEST KITCHEN · 3D', quiz: 'THE LIVE STAGE · 3D' }
let renderer: THREE.WebGLRenderer | undefined
let frame = 0
let resizeObserver: ResizeObserver | undefined
let down = false
let lastX = 0
let targetRotation = 0
const material = (color: string, roughness = 0.7) => new THREE.MeshStandardMaterial({ color, roughness, metalness: 0.2 })
onMounted(() => {
  if (!canvas.value || !host.value) return
  try {
    const scene = new THREE.Scene()
    scene.background = new THREE.Color('#151918')
    scene.fog = new THREE.Fog('#151918', 8, 22)
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100)
    camera.position.set(0, 3.1, 10.5)
    camera.lookAt(0, 1.25, 0)
    renderer = new THREE.WebGLRenderer({ canvas: canvas.value, antialias: true, alpha: false })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
    scene.add(new THREE.HemisphereLight('#d7f7dd', '#1c2925', 2.2))
    const key = new THREE.DirectionalLight('#fff0d0', 3.2)
    key.position.set(-3, 7, 5); key.castShadow = true; scene.add(key)
    const world = new THREE.Group(); scene.add(world)
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 18), material('#26302b'))
    floor.rotation.x = -Math.PI / 2; floor.position.y = -0.03; floor.receiveShadow = true; world.add(floor)
    const grid = new THREE.GridHelper(18, 18, '#667a61', '#435047'); grid.position.y = 0.005; world.add(grid)
    const accent = material(props.theme === 'mystery' ? '#d2ff68' : props.theme === 'kitchen' ? '#ff815f' : '#72e8d3')
    const dark = material('#51645c')
    const pale = material('#d7ddd0')
    const metal = new THREE.MeshStandardMaterial({ color: '#a3b7ad', metalness: 0.8, roughness: 0.22 })
    const addBox = (x: number, y: number, z: number, w: number, h: number, d: number, mat: THREE.Material, rot = 0) => {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat)
      mesh.position.set(x, y, z); mesh.rotation.y = rot; mesh.castShadow = true; mesh.receiveShadow = true; world.add(mesh); return mesh
    }
    if (props.theme === 'mystery') {
      addBox(-3.4, 2.1, -2.2, 0.3, 4.2, 0.35, dark); addBox(3.4, 2.1, -2.2, 0.3, 4.2, 0.35, dark)
      addBox(0, 4.1, -2.2, 7, 0.3, 0.35, dark)
      for (const x of [-2.35, 0, 2.35]) {
        addBox(x, 1.75, -2.05, 1.48, 2.3, 0.09, material('#4a332e'))
        addBox(x, 1.82, -1.98, 0.85, 1.2, 0.1, material('#19211e'))
        addBox(x, 1.82, -1.9, 0.065, 1.15, 0.05, accent)
      }
      addBox(0, 0.48, -0.2, 2.6, 0.24, 1.35, pale)
      for (const x of [-1.05, 1.05]) addBox(x, 0.22, -0.2, 0.13, 0.5, 0.12, dark)
      const lamp = new THREE.Mesh(new THREE.ConeGeometry(0.42, 0.6, 8), accent); lamp.position.set(0, 3.4, -1.5); lamp.rotation.z = Math.PI; world.add(lamp)
    } else if (props.theme === 'kitchen') {
      addBox(0, 0.64, -0.6, 6.8, 0.22, 2.1, pale)
      for (const x of [-2.8, -1.4, 0, 1.4, 2.8]) addBox(x, 0.31, -0.6, 0.12, 0.55, 1.75, dark)
      addBox(-2.5, 1.6, -2.2, 1.7, 2.5, 0.22, material('#343d38'))
      addBox(2.6, 1.7, -2.4, 1.1, 2.8, 0.24, material('#9e5542'))
      const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.72, 0.64, 0.7, 24), metal); pot.position.set(-1.2, 1.18, -0.35); pot.castShadow = true; world.add(pot)
      const lid = new THREE.Mesh(new THREE.CylinderGeometry(0.68, 0.68, 0.08, 24), accent); lid.position.set(-1.2, 1.57, -0.35); world.add(lid)
      const board = new THREE.Mesh(new THREE.BoxGeometry(1.15, 0.12, 0.85), material('#bd825d')); board.position.set(1.15, 0.86, -0.25); world.add(board)
      for (let i = 0; i < 3; i++) { const veg = new THREE.Mesh(new THREE.SphereGeometry(0.19, 12, 12), i === 1 ? accent : material('#bf5945')); veg.position.set(0.85 + i * 0.3, 1.05, -0.24); world.add(veg) }
    } else {
      addBox(0, 0.38, -0.5, 7.2, 0.25, 2.6, dark)
      const podium = (x: number, y: number, color: string, h: number) => {
        const p = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.8, h, 8), material(color)); p.position.set(x, y, -0.2); p.castShadow = true; world.add(p)
      }
      podium(-2.3, 1.25, '#55a99d', 1.7); podium(0, 0.95, '#d7ff78', 1.1); podium(2.3, 1.08, '#d8755c', 1.35)
      const ring = new THREE.Mesh(new THREE.TorusGeometry(2.75, 0.045, 8, 64), accent); ring.position.set(0, 2.8, -2.1); world.add(ring)
      for (let i = 0; i < 8; i++) { const spot = new THREE.Mesh(new THREE.SphereGeometry(0.06, 8, 8), pale); const a = i * Math.PI / 4; spot.position.set(Math.cos(a) * 3.25, 2.8 + Math.sin(a) * 0.6, -2.05); world.add(spot) }
    }
    const resize = () => {
      if (!host.value || !renderer) return
      const w = host.value.clientWidth; const h = host.value.clientHeight
      if (!w || !h) return
      renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix()
    }
    resizeObserver = new ResizeObserver(resize); resizeObserver.observe(host.value); resize()
    const pointerDown = (event: PointerEvent) => { down = true; lastX = event.clientX; canvas.value?.setPointerCapture(event.pointerId) }
    const pointerMove = (event: PointerEvent) => { if (down) { targetRotation += (event.clientX - lastX) * 0.006; lastX = event.clientX } }
    const pointerUp = () => { down = false }
    canvas.value.addEventListener('pointerdown', pointerDown)
    canvas.value.addEventListener('pointermove', pointerMove)
    canvas.value.addEventListener('pointerup', pointerUp)
    canvas.value.addEventListener('pointercancel', pointerUp)
    const animate = (time: number) => {
      frame = requestAnimationFrame(animate)
      world.rotation.y += (targetRotation - world.rotation.y) * 0.055
      world.position.y = Math.sin(time * 0.0006) * 0.035
      renderer?.render(scene, camera)
    }
    frame = requestAnimationFrame(animate)
    onBeforeUnmount(() => {
      cancelAnimationFrame(frame); resizeObserver?.disconnect()
      canvas.value?.removeEventListener('pointerdown', pointerDown)
      canvas.value?.removeEventListener('pointermove', pointerMove)
      canvas.value?.removeEventListener('pointerup', pointerUp)
      renderer?.dispose(); renderer = undefined
    })
  } catch (error) {
    console.warn('3D scene is unavailable in this browser.', error)
  }
})
</script>
