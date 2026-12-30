// STATIC_EXPORT=1 writes plain files to out/ for Cloudflare. Without it, `next start` serves the app (Docker).
export default process.env.STATIC_EXPORT === "1" ? { output: "export" } : {};
