/**
 * Elpis 领域基础模型：智能预约服务中台 (modelKey = appointment)
 * 一份基础 DSL 模型，可派生出「智慧医疗门诊 (clinic)」「高端美业沙龙 (salon)」等多个子项目
 */
module.exports = {
  model: 'dashboard',
  name: '智能预约服务中台',
  desc: '面向多门店/多业态的通用预约排班与 AI 管家基类模型',
  menu: [
    {
      key: 'booking',
      name: '预约工单管理',
      menuType: 'module',
      moduleType: 'schema',
      schemaConfig: {
        api: '/api/proj/booking',
        schema: {
          type: 'object',
          properties: {
            booking_id: {
              type: 'string',
              label: '预约单号',
              tableOption: {
                width: 170,
                'show-overflow-tooltip': true,
              },
              editFormOption: {
                comType: 'input',
                disabled: true,
              },
              detailPanelOption: {},
            },
            customer_name: {
              type: 'string',
              label: '客户姓名',
              minLength: 2,
              maxLength: 20,
              tableOption: {
                width: 130,
              },
              searchOption: {
                comType: 'input',
                default: '',
              },
              createFormOption: {
                comType: 'input',
                default: '',
              },
              editFormOption: {
                comType: 'input',
              },
              detailPanelOption: {},
            },
            customer_phone: {
              type: 'string',
              label: '联系电话',
              minLength: 6,
              maxLength: 20,
              tableOption: {
                width: 140,
              },
              searchOption: {
                comType: 'input',
                default: '',
              },
              createFormOption: {
                comType: 'input',
                default: '13800138000',
              },
              editFormOption: {
                comType: 'input',
              },
              detailPanelOption: {},
            },
            service_name: {
              type: 'string',
              label: '预约服务项目',
              tableOption: {
                width: 200,
                'show-overflow-tooltip': true,
              },
              searchOption: {
                comType: 'dynamicSelect',
                api: '/api/proj/service_enum/list',
              },
              createFormOption: {
                comType: 'input',
                default: '',
              },
              editFormOption: {
                comType: 'input',
              },
              detailPanelOption: {},
            },
            appointment_time: {
              type: 'string',
              label: '预约时段',
              tableOption: {
                width: 180,
              },
              createFormOption: {
                comType: 'input',
                default: '2026-12-30 10:00',
              },
              editFormOption: {
                comType: 'input',
              },
              detailPanelOption: {},
            },
            fee: {
              type: 'number',
              label: '预估费用(元)',
              minimum: 0,
              maximum: 99999,
              tableOption: {
                width: 120,
                toFixed: 2,
              },
              createFormOption: {
                comType: 'inputNumber',
                default: 100,
              },
              editFormOption: {
                comType: 'inputNumber',
              },
              detailPanelOption: {},
            },
            status: {
              type: 'string',
              label: '预约状态',
              tableOption: {
                width: 110,
              },
              searchOption: {
                comType: 'select',
                default: '',
                enumList: [
                  { label: '全部状态', value: '' },
                  { label: '待确认', value: '待确认' },
                  { label: '已确认', value: '已确认' },
                  { label: '已完成', value: '已完成' },
                  { label: '已取消', value: '已取消' },
                ],
              },
              createFormOption: {
                comType: 'select',
                default: '待确认',
                enumList: [
                  { label: '待确认', value: '待确认' },
                  { label: '已确认', value: '已确认' },
                ],
              },
              editFormOption: {
                comType: 'select',
                enumList: [
                  { label: '待确认', value: '待确认' },
                  { label: '已确认', value: '已确认' },
                  { label: '已完成', value: '已完成' },
                  { label: '已取消', value: '已取消' },
                ],
              },
              detailPanelOption: {},
            },
            remark: {
              type: 'string',
              label: '备注诉求',
              tableOption: {
                'show-overflow-tooltip': true,
              },
              createFormOption: {
                comType: 'input',
                default: '',
              },
              editFormOption: {
                comType: 'input',
              },
              detailPanelOption: {},
            },
            create_time: {
              type: 'string',
              label: '创建时间',
              tableOption: {
                width: 170,
              },
              detailPanelOption: {},
            },
          },
          required: ['customer_name', 'customer_phone', 'service_name', 'appointment_time'],
        },
        tableConfig: {
          headerButtons: [
            {
              key: 'create-booking',
              label: '新增预约单',
              eventKey: 'showComponent',
              eventOption: {
                comName: 'createForm',
              },
              type: 'primary',
              plain: false,
            },
          ],
          rowButtons: [
            {
              key: 'detail-booking',
              label: '详情',
              eventKey: 'showComponent',
              eventOption: {
                comName: 'detailPanel',
              },
              type: 'primary',
            },
            {
              key: 'edit-booking',
              label: '变更/核销',
              eventKey: 'showComponent',
              eventOption: {
                comName: 'editForm',
              },
              type: 'warning',
            },
            {
              key: 'delete-booking',
              label: '取消删除',
              eventKey: 'remove',
              eventOption: {
                params: {
                  booking_id: 'schema::booking_id',
                },
              },
              type: 'danger',
            },
          ],
        },
        componentConfig: {
          createForm: {
            title: '新建客户预约单',
            saveBtnText: '提交预约',
          },
          editForm: {
            mainKey: 'booking_id',
            title: '变更预约信息 / 状态核销',
            saveBtnText: '保存变更',
          },
          detailPanel: {
            mainKey: 'booking_id',
            title: '预约工单详情',
          },
        },
      },
    },
    {
      key: 'service-catalog',
      name: '服务目录配置',
      menuType: 'module',
      moduleType: 'schema',
      schemaConfig: {
        api: '/api/proj/service-item',
        schema: {
          type: 'object',
          properties: {
            service_id: {
              type: 'string',
              label: '项目编号',
              tableOption: { width: 150 },
              editFormOption: { comType: 'input', disabled: true },
              detailPanelOption: {},
            },
            service_name: {
              type: 'string',
              label: '项目名称',
              minLength: 2,
              maxLength: 40,
              tableOption: { width: 220 },
              searchOption: { comType: 'input', default: '' },
              createFormOption: { comType: 'input', default: '' },
              editFormOption: { comType: 'input' },
              detailPanelOption: {},
            },
            provider_name: {
              type: 'string',
              label: '负责人/专家',
              tableOption: { width: 150 },
              searchOption: { comType: 'input', default: '' },
              createFormOption: { comType: 'input', default: '' },
              editFormOption: { comType: 'input' },
              detailPanelOption: {},
            },
            duration_min: {
              type: 'number',
              label: '标准时长(分钟)',
              minimum: 10,
              maximum: 480,
              tableOption: { width: 140 },
              createFormOption: { comType: 'inputNumber', default: 45 },
              editFormOption: { comType: 'inputNumber' },
              detailPanelOption: {},
            },
            price: {
              type: 'number',
              label: '标准单价(元)',
              minimum: 0,
              maximum: 99999,
              tableOption: { width: 130, toFixed: 2 },
              createFormOption: { comType: 'inputNumber', default: 120 },
              editFormOption: { comType: 'inputNumber' },
              detailPanelOption: {},
            },
            quota: {
              type: 'number',
              label: '每日可约名额',
              minimum: 1,
              maximum: 500,
              tableOption: { width: 130 },
              createFormOption: { comType: 'inputNumber', default: 20 },
              editFormOption: { comType: 'inputNumber' },
              detailPanelOption: {},
            },
          },
          required: ['service_name', 'provider_name'],
        },
        tableConfig: {
          headerButtons: [
            {
              key: 'add-service',
              label: '新增服务项目',
              eventKey: 'showComponent',
              eventOption: { comName: 'createForm' },
              type: 'primary',
            },
          ],
          rowButtons: [
            {
              key: 'detail-service',
              label: '详情',
              eventKey: 'showComponent',
              eventOption: { comName: 'detailPanel' },
              type: 'primary',
            },
            {
              key: 'edit-service',
              label: '编辑',
              eventKey: 'showComponent',
              eventOption: { comName: 'editForm' },
              type: 'warning',
            },
            {
              key: 'del-service',
              label: '下架',
              eventKey: 'remove',
              eventOption: { params: { service_id: 'schema::service_id' } },
              type: 'danger',
            },
          ],
        },
        componentConfig: {
          createForm: { title: '新增可预约服务项目', saveBtnText: '确认上架' },
          editForm: { mainKey: 'service_id', title: '编辑服务项目', saveBtnText: '保存修改' },
          detailPanel: { mainKey: 'service_id', title: '服务项目详情' },
        },
      },
    },
    {
      key: 'ai-workbench',
      name: 'AI 预约工作台',
      menuType: 'module',
      moduleType: 'custom',
      customConfig: {
        path: '/ai-workbench',
      },
      agentConfig: {
        agentName: 'appointment-assistant',
        welcomeTip: '支持自然语言查询今日排期、统计核销率或快速登记新预约单',
      },
    },
  ],
};

