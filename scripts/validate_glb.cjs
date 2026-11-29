"use strict";

const fs = require("node:fs");

async function main() {
  const [, , glbPath, validatorModule] = process.argv;
  if (!glbPath || !validatorModule) {
    throw new Error("Usage: node scripts/validate_glb.cjs <artifact.glb> <validator-module>");
  }
  const validator = require(validatorModule);
  const bytes = new Uint8Array(fs.readFileSync(glbPath));
  const result = await validator.validateBytes(bytes, {
    uri: glbPath,
    maxIssues: 1000,
  });
  const summary = {
    errors: result.issues.numErrors,
    warnings: result.issues.numWarnings,
    infos: result.issues.numInfos,
    hints: result.issues.numHints,
    messages: result.issues.messages,
  };
  console.log(JSON.stringify(summary, null, 2));
  if (summary.errors || summary.warnings) {
    process.exitCode = 1;
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
