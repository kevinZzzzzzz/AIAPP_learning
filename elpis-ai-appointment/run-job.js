const { jobStart } = require('@fsiaonma/elpis');

jobStart('daily-summary', {
  input: { projKey: 'clinic' },
  timeoutMs: 30000,
})
  .then((result) => {
    console.log('\n[Elpis Job 执行成功] 每日预约运营摘要：');
    console.log(JSON.stringify(result, null, 2));
  })
  .catch((err) => {
    console.error('[Elpis Job 执行异常]:', err);
    process.exitCode = 1;
  });

