module.exports = {
  name: 'Elpis 智能预约管理中台',
  apiSignVerify: {
    // 免签名白名单：方便健康检查及命令行快速验证
    whiteList: ['/api/health'],
  },
  ai: {
    runtime: {
      maxIterations: 6,
    },
    guardrail: {
      validateArguments: true,
      blockedKeywords: ['drop table', 'rm -rf'],
    },
  },
};

