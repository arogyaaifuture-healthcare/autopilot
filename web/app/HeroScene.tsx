"use client";
import { useEffect, useRef } from "react";
import * as THREE from "three";

/** A glass "film reel" of orbiting frames around a glowing core. Reacts to the pointer; pauses when the tab is hidden;
 *  renders a single still frame when the user prefers reduced motion. Everything is disposed on unmount. */
export default function HeroScene() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
    camera.position.set(0, 0.6, 9);

    const group = new THREE.Group();
    scene.add(group);
    const core = new THREE.Mesh(new THREE.IcosahedronGeometry(1.15, 1), new THREE.MeshBasicMaterial({ color: 0xff3d71, wireframe: true, transparent: true, opacity: 0.85 }));
    group.add(core);
    const glow = new THREE.Mesh(new THREE.SphereGeometry(0.7, 32, 32), new THREE.MeshBasicMaterial({ color: 0x7c5cff, transparent: true, opacity: 0.55 }));
    group.add(glow);

    // 14 "video frames" on a ring, each a thin glass plate with a bright edge
    const frames: THREE.Group[] = [];
    const plate = new THREE.PlaneGeometry(1.5, 0.92);
    const edge = new THREE.EdgesGeometry(plate);
    for (let i = 0; i < 14; i++) {
      const g = new THREE.Group();
      g.add(new THREE.Mesh(plate, new THREE.MeshBasicMaterial({ color: i % 2 ? 0x7c5cff : 0xff3d71, transparent: true, opacity: 0.14, side: THREE.DoubleSide })));
      g.add(new THREE.LineSegments(edge, new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.7 })));
      const a = (i / 14) * Math.PI * 2;
      g.position.set(Math.cos(a) * 3.4, Math.sin(a * 2) * 0.35, Math.sin(a) * 3.4);
      g.rotation.y = -a + Math.PI / 2;
      group.add(g);
      frames.push(g);
    }

    // particle dust
    const N = 900, pos = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) { const r = 2 + Math.random() * 5, t = Math.random() * Math.PI * 2, y = (Math.random() - 0.5) * 5; pos.set([Math.cos(t) * r, y, Math.sin(t) * r], i * 3); }
    const dustGeo = new THREE.BufferGeometry();
    dustGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const dust = new THREE.Points(dustGeo, new THREE.PointsMaterial({ size: 0.03, color: 0xffffff, transparent: true, opacity: 0.55, depthWrite: false }));
    scene.add(dust);

    const size = () => { const w = el.clientWidth, h = el.clientHeight; renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); };
    size();
    const ro = new ResizeObserver(size); ro.observe(el);
    const mouse = { x: 0, y: 0 };
    const move = (e: PointerEvent) => { mouse.x = (e.clientX / window.innerWidth - 0.5) * 2; mouse.y = (e.clientY / window.innerHeight - 0.5) * 2; };
    window.addEventListener("pointermove", move);

    let raf = 0, t = 0, visible = true;
    const draw = () => {
      t += 0.005;
      group.rotation.y = t * 0.9 + mouse.x * 0.5;
      group.rotation.x = 0.28 + mouse.y * 0.18;
      core.rotation.x = t * 1.4; core.rotation.z = t;
      glow.scale.setScalar(1 + Math.sin(t * 4) * 0.06);
      frames.forEach((f, i) => { f.position.y = Math.sin(t * 2 + i) * 0.35; });
      dust.rotation.y = -t * 0.25;
      renderer.render(scene, camera);
      if (!reduce && visible) raf = requestAnimationFrame(draw);
    };
    draw();
    const vis = () => { visible = !document.hidden; if (visible && !reduce) { cancelAnimationFrame(raf); raf = requestAnimationFrame(draw); } };
    document.addEventListener("visibilitychange", vis);

    return () => {
      cancelAnimationFrame(raf); ro.disconnect();
      window.removeEventListener("pointermove", move); document.removeEventListener("visibilitychange", vis);
      scene.traverse((o) => { const m = o as THREE.Mesh; m.geometry?.dispose?.(); const mat = m.material as THREE.Material | THREE.Material[] | undefined; (Array.isArray(mat) ? mat : mat ? [mat] : []).forEach((x) => x.dispose()); });
      renderer.dispose(); renderer.domElement.remove();
    };
  }, []);
  return <div ref={ref} className="hero3d" aria-hidden="true" />;
}
