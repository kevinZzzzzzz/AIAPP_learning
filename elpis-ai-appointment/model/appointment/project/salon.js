/**
 * 子项目 2：悦己高端美业沙龙预约系统 (proj_key = salon)
 * 继承自 model/appointment/model.js，定制美业会员预约术语并扩展二级侧边栏菜单
 */
module.exports = {
  name: '悦己高端美业沙龙',
  desc: 'SPA 护肤与造型定制预约、主理人排班及 AI 会员管家系统',
  homePage: '/schema?proj_key=salon&key=booking',
  menu: [
    {
      key: 'booking',
      name: '会员到店预约',
      schemaConfig: {
        schema: {
          properties: {
            customer_name: {
              label: 'VIP 会员姓名',
            },
            service_name: {
              label: '护理套餐项目',
            },
            fee: {
              label: '套餐金额(元)',
            },
            remark: {
              label: '肤质偏好 / 房间要求',
            },
          },
        },
        componentConfig: {
          createForm: {
            title: '新建 VIP 到店护理预约',
            saveBtnText: '锁定档期',
          },
        },
      },
    },
    {
      key: 'service-catalog',
      name: 'SPA 套餐与主理人',
      schemaConfig: {
        schema: {
          properties: {
            service_name: { label: '护理套餐名称' },
            provider_name: { label: '高级主理人/技师' },
            quota: { label: '每日接待席位' },
          },
        },
      },
    },
    {
      key: 'ai-workbench',
      name: 'AI 会员排期管家',
      agentConfig: {
        agentName: 'appointment-assistant',
        sceneTitle: '高端美业沙龙 AI 档期与会员助手',
        quickPrompts: [
          '查询沙龙所有待确认的 VIP 护理预约',
          '查看当前沙龙营收预估与热门护理套餐统计',
          '帮林微澜预约后天下午 14:30 的法式精油深层舒缓 SPA，电话 13688889999',
        ],
      },
    },
    // 子项目独有扩展菜单（演示 Sider 二级侧边栏布局继承扩展）
    {
      key: 'salon-ops',
      name: '门店运营中心',
      menuType: 'module',
      moduleType: 'sider',
      siderConfig: {
        menu: [
          {
            key: 'sider-workbench',
            name: '实时经营看板',
            menuType: 'module',
            moduleType: 'custom',
            customConfig: {
              path: '/ai-workbench',
            },
          },
          {
            key: 'sider-booking-audit',
            name: '全部预约台账',
            menuType: 'module',
            moduleType: 'schema',
            schemaConfig: {
              api: '/api/proj/booking',
              schema: {
                type: 'object',
                properties: {
                  booking_id: { type: 'string', label: '预约单号', tableOption: { width: 170 } },
                  customer_name: {
                    type: 'string',
                    label: '会员姓名',
                    tableOption: { width: 140 },
                    searchOption: { comType: 'input' },
                  },
                  service_name: { type: 'string', label: '护理套餐', tableOption: { width: 220 } },
                  appointment_time: { type: 'string', label: '到店时间', tableOption: { width: 180 } },
                  status: { type: 'string', label: '状态', tableOption: { width: 120 } },
                },
              },
              tableConfig: { headerButtons: [], rowButtons: [] },
              componentConfig: {},
            },
          },
        ],
      },
    },
  ],
};

