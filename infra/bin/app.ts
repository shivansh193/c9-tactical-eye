import { App } from "aws-cdk-lib";
import { TacticalEyeStack } from "../lib/stack";

const app = new App();
new TacticalEyeStack(app, "TacticalEye", {
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: "us-east-1" },
});
