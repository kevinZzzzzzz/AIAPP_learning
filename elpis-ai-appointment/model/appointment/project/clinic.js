/**
 * 子项目 1：仁心智慧医疗门诊预约系统 (proj_key = clinic)
 * 继承自 model/appointment/model.js，覆盖医疗行业专属术语与配置
 */
module.exports = {
  name: '仁心智慧医疗门诊',
  desc: '专科门诊分时段挂号、专家号源排班与 AI 导诊预约系统',
  homePage: '/schema?proj_key=clinic&key=booking',
  menu: [
    {
      key: 'booking',
      name: '门诊挂号预约',
      schemaConfig: {
        schema: {
          properties: {
            customer_name: {
              label: '就诊人姓名',
            },
            service_name: {
              label: '挂号科室 / 专家',
            },
            fee: {
              label: '诊查费(元)',
            },
            remark: {
              label: '主诉症状 / 病史备注',
            },
          },
        },
        componentConfig: {
          createForm: {
            title: '新增门诊预约挂号',
            saveBtnText: '确认挂号',
          },
        },
      },
    },
    {
      key: 'service-catalog',
      name: '科室与专家号源',
      schemaConfig: {
        schema: {
          properties: {
            service_name: { label: '门诊科室名称' },
            provider_name: { label: '出诊主任医师' },
            quota: { label: '单日放号量' },
          },
        },
      },
    },
    {
      key: 'ai-workbench',
      name: 'AI 智能导诊与看板',
      agentConfig: {
        agentName: 'appointment-assistant',
        sceneTitle: '智慧门诊 AI 导诊与排班管家',
        quickPrompts: [
          '查询当前门诊所有待确认的预约挂号单',
          '统计今日各科室预约总量与待核销情况',
          '帮陈晓雯预约明天上午 09:30 的口腔正畸专家门诊，电话 13912345678',
        ],
      },
    },
  ],
};

