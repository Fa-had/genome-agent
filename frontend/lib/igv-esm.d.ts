// igv's package.json sends browser bundles to a file without exports, so genome-view.tsx imports
// the ES module file by its path. That file has the same types as the package.
declare module "igv/dist/igv.esm.min.js" {
  export { default } from "igv";
}
