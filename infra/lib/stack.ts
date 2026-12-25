// The public demo: invented matches only. Never point this at licensed data.
import * as path from "node:path";
import { CfnOutput, Duration, IgnoreMode, RemovalPolicy, Stack, type StackProps } from "aws-cdk-lib";
import { HttpApi, type CfnStage } from "aws-cdk-lib/aws-apigatewayv2";
import { HttpLambdaIntegration } from "aws-cdk-lib/aws-apigatewayv2-integrations";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import { HttpOrigin } from "aws-cdk-lib/aws-cloudfront-origins";
import { AttributeType, BillingMode, Table } from "aws-cdk-lib/aws-dynamodb";
import { Platform } from "aws-cdk-lib/aws-ecr-assets";
import { Rule, Schedule } from "aws-cdk-lib/aws-events";
import { LambdaFunction } from "aws-cdk-lib/aws-events-targets";
import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Architecture, DockerImageCode, DockerImageFunction } from "aws-cdk-lib/aws-lambda";
import { LogGroup, RetentionDays } from "aws-cdk-lib/aws-logs";
import { BlockPublicAccess, Bucket } from "aws-cdk-lib/aws-s3";
import type { Construct } from "constructs";

export class TacticalEyeStack extends Stack {
  constructor(scope: Construct, id: string, props?: StackProps) {
    super(scope, id, props);

    const model = this.node.tryGetContext("reportModel") ?? "us.amazon.nova-pro-v1:0";

    // Visitors' private copies of the sample data.
    const bucket = new Bucket(this, "Sandboxes", {
      blockPublicAccess: BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      lifecycleRules: [{ expiration: Duration.days(3) }],
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });
    const table = new Table(this, "Reports", {
      partitionKey: { name: "pk", type: AttributeType.STRING },
      billingMode: BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: "expires",
      removalPolicy: RemovalPolicy.DESTROY,
    });

    const fn = new DockerImageFunction(this, "Api", {
      code: DockerImageCode.fromImageAsset(path.join(__dirname, "../.."), {
        file: "Dockerfile.lambda",
        platform: Platform.LINUX_ARM64,
        ignoreMode: IgnoreMode.DOCKER,
      }),
      architecture: Architecture.ARM_64,
      memorySize: 2048,
      timeout: Duration.seconds(29),
      logGroup: new LogGroup(this, "ApiLogs", {
        retention: RetentionDays.ONE_WEEK,
        removalPolicy: RemovalPolicy.DESTROY,
      }),
      environment: {
        TACTICALEYE_BUCKET: bucket.bucketName,
        TACTICALEYE_REPORT_TABLE: table.tableName,
        TACTICALEYE_REPORT_MODEL: model,
      },
    });
    new Rule(this, "KeepWarm", {
      schedule: Schedule.rate(Duration.minutes(5)),
      targets: [new LambdaFunction(fn)],
    });
    bucket.grantReadWrite(fn);
    // Lets a missing object answer 404 rather than 403.
    fn.addToRolePolicy(new PolicyStatement({ actions: ["s3:ListBucket"], resources: [bucket.bucketArn] }));
    table.grantReadWriteData(fn);
    // A cross-region profile needs the profile and the model in each region.
    fn.addToRolePolicy(new PolicyStatement({
      actions: ["bedrock:InvokeModel"],
      resources: [
        `arn:aws:bedrock:${this.region}:${this.account}:inference-profile/${model}`,
        `arn:aws:bedrock:*::foundation-model/${model.replace(/^(us|global)\./, "")}`,
      ],
    }));

    const api = new HttpApi(this, "Http", {
      defaultIntegration: new HttpLambdaIntegration("ApiIntegration", fn),
    });
    // A ceiling on what a public link can cost.
    (api.defaultStage!.node.defaultChild as CfnStage).defaultRouteSettings = {
      throttlingRateLimit: 20,
      throttlingBurstLimit: 40,
    };

    const origin = new HttpOrigin(`${api.apiId}.execute-api.${this.region}.amazonaws.com`);
    const cdn = new cloudfront.Distribution(this, "Cdn", {
      defaultBehavior: {
        origin,
        allowedMethods: cloudfront.AllowedMethods.ALLOW_ALL,
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        // Answers differ per visitor, so nothing from the API is cached.
        cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
        originRequestPolicy: cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
      },
      additionalBehaviors: {
        "/_next/static/*": {
          origin,
          viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
          cachePolicy: cloudfront.CachePolicy.CACHING_OPTIMIZED,
        },
      },
    });

    new CfnOutput(this, "Url", { value: `https://${cdn.distributionDomainName}` });
  }
}
