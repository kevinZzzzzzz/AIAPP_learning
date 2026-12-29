import {
  Body,
  Controller,
  Delete,
  Get,
  Optional,
  Post,
  Put,
  Query,
  Req,
} from '@nestjs/common';
import { BaseController, LangGraphOrchestratorService } from '@fsiaonma/elpis/nest';
import type { Request } from 'express';
import { AppointmentRepository } from '../store/appointment-data';

type ProjRequest = Request & { projKey?: string };

@Controller('api/proj')
export class BookingController extends BaseController {
  constructor(
    @Optional()
    private readonly orchestrator?: LangGraphOrchestratorService,
  ) {
    super();
  }

  /**
   * 1. SchemaTable 分页与多条件搜索接口
   * GET /api/proj/booking/list
   */
  @Get('booking/list')
  getBookingList(@Req() req: ProjRequest, @Query() query: Record<string, string>) {
    const projKey = req.projKey || 'clinic';
    const { list, total } = AppointmentRepository.listBookings(projKey, query);
    return this.success(list, { total, projKey });
  }

  /**
   * 2. SchemaForm 编辑回填 & DetailPanel 详情查询接口
   * GET /api/proj/booking?booking_id=xxx
   */
  @Get('booking')
  getBookingDetail(@Req() req: ProjRequest, @Query('booking_id') bookingId: string) {
    const projKey = req.projKey || 'clinic';
    const item = AppointmentRepository.getBooking(projKey, bookingId);
    if (!item) {
      return this.fail(`未找到预约单: ${bookingId}`, 40400);
    }
    return this.success(item);
  }

  /**
   * 3. SchemaForm 新增保存接口
   * POST /api/proj/booking
   */
  @Post('booking')
  createBooking(@Req() req: ProjRequest, @Body() body: Record<string, unknown>) {
    const projKey = req.projKey || 'clinic';
    const created = AppointmentRepository.createBooking(projKey, body);
    return this.success(created);
  }

  /**
   * 4. SchemaForm 修改保存接口
   * PUT /api/proj/booking
   */
  @Put('booking')
  updateBooking(@Req() req: ProjRequest, @Body() body: Record<string, unknown>) {
    const projKey = req.projKey || 'clinic';
    const updated = AppointmentRepository.updateBooking(projKey, body);
    if (!updated) {
      return this.fail('目标预约单不存在，无法更新', 40400);
    }
    return this.success(updated);
  }

  /**
   * 5. SchemaTable 行级删除接口
   * DELETE /api/proj/booking
   */
  @Delete('booking')
  removeBooking(@Req() req: ProjRequest, @Body() body: { booking_id?: string }) {
    const projKey = req.projKey || 'clinic';
    if (!body?.booking_id) {
      return this.fail('缺少参数 booking_id', 442);
    }
    const ok = AppointmentRepository.deleteBooking(projKey, body.booking_id);
    return this.success({ deleted: ok, booking_id: body.booking_id });
  }

  /**
   * 6. SchemaSearchBar 动态下拉选项数据源 (comType: 'dynamicSelect')
   * GET /api/proj/service_enum/list
   */
  @Get('service_enum/list')
  getServiceEnums(@Req() req: ProjRequest) {
    const projKey = req.projKey || 'clinic';
    return this.success(AppointmentRepository.getServiceEnumList(projKey));
  }

  /**
   * 7. 自定义视图 AI 工作台的实时看板指标接口
   * GET /api/proj/stats
   */
  @Get('stats')
  getProjectStats(@Req() req: ProjRequest) {
    const projKey = req.projKey || 'clinic';
    return this.success(AppointmentRepository.getStats(projKey));
  }

  /**
   * 8. 智能预约管家对话接口：
   * - 若已配置 LLM_API_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY，自动驱动 Elpis 内置 LangGraph Agent (appointment-assistant) 调用业务 Skill；
   * - 若本地尚未配置外部大模型 Key，无缝降级为本地确定性 Skill 引擎执行，保证开箱即可体验完整预约查询与创建闭环！
   */
  @Post('ai-chat')
  async chatWithAssistant(
    @Req() req: ProjRequest,
    @Body() body: { input?: string; threadId?: string },
  ) {
    const projKey = req.projKey || 'clinic';
    const userText = String(body?.input || '').trim();
    if (!userText) {
      return this.fail('请输入指令内容', 442);
    }

    const hasApiKey = Boolean(
      process.env.LLM_API_KEY ||
        process.env.DEEPSEEK_API_KEY ||
        process.env.OPENAI_API_KEY,
    );

    if (hasApiKey && this.orchestrator) {
      try {
        const result = await this.orchestrator.run(
          'appointment-assistant',
          `[当前项目标识 projKey=${projKey}] 用户诉求：${userText}`,
          { threadId: body?.threadId || `thread-${projKey}` },
        );
        return this.success({
          mode: 'langgraph-llm',
          output: result.output,
          steps: result.steps || [],
        });
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : String(err);
        return this.fail(`LLM Agent 调用失败: ${msg}`, 50000);
      }
    }

    // 本地零依赖智能 Skill 编排回退模式（免 Key 即刻体验）
    return this.success(this.runLocalSkillSimulation(projKey, userText));
  }

  private runLocalSkillSimulation(projKey: string, text: string) {
    const stats = AppointmentRepository.getStats(projKey);
    const services = AppointmentRepository.getServicesBucket(projKey);

    // 意图 1：创建预约（匹配 "帮XXX预约..."）
    if (text.includes('预约') && (text.includes('帮') || text.includes('新建') || text.includes('登记') || /1[3-9]\d{9}/.test(text))) {
      const phoneMatch = text.match(/1[3-9]\d{9}/);
      const nameMatch = text.match(/帮([\u4e00-\u9fa5A-Za-z]{2,8})预约/);
      const matchedService =
        services.find((s) => text.includes(s.service_name.slice(0, 4))) || services[0];
      const timeMatch = text.match(
        /(明天|后天|\d{4}-\d{2}-\d{2})[^，,。]*?(\d{1,2}:\d{2})/,
      );

      const created = AppointmentRepository.createBooking(projKey, {
        customer_name: nameMatch ? nameMatch[1] : '智能登记客户',
        customer_phone: phoneMatch ? phoneMatch[0] : '13800138000',
        service_name: matchedService ? matchedService.service_name : '标准预约服务',
        appointment_time: timeMatch ? `${timeMatch[1]} ${timeMatch[2]}` : '2026-12-30 10:00',
        fee: matchedService ? matchedService.price : 100,
        status: '待确认',
        remark: `由 AI 预约管家自动创建（原指令：${text}）`,
      });

      return {
        mode: 'local-skill-engine',
        output: `已为您调用 [booking-create] Skill 成功登记预约单！\n• 单号：${created.booking_id}\n• 客户：${created.customer_name}（${created.customer_phone}）\n• 项目：${created.service_name}（¥${created.fee}）\n• 时段：${created.appointment_time}\n您可以切回左侧「预约管理」Schema 页面查看刚刚新增的记录。`,
        steps: [
          { type: 'plan', detail: '识别到新增预约意图，准备执行 booking-create Skill' },
          { type: 'skill', name: 'booking-create', output: created },
          { type: 'final', detail: '预约单写入成功并返回确认摘要' },
        ],
      };
    }

    // 意图 2：查询待确认预约
    if (text.includes('待确认')) {
      const pending = AppointmentRepository.getBookingsBucket(projKey).filter(
        (b) => b.status === '待确认',
      );
      const lines = pending
        .map(
          (b) =>
            `• [${b.booking_id}] ${b.customer_name} - ${b.service_name}（${b.appointment_time}）`,
        )
        .join('\n');
      return {
        mode: 'local-skill-engine',
        output: `已调用 [booking-query] Skill 查询当前项目（${projKey}），共有 ${pending.length} 笔【待确认】预约单：\n${lines || '暂无待确认工单'}`,
        steps: [
          { type: 'plan', detail: '按状态 status="待确认" 调用 booking-query Skill' },
          { type: 'skill', name: 'booking-query', count: pending.length },
          { type: 'final', detail: '汇总待确认清单' },
        ],
      };
    }

    // 默认意图：综合统计排期播报
    return {
      mode: 'local-skill-engine',
      output:
        `【${projKey === 'clinic' ? '仁心智慧医疗门诊' : '悦己高端美业沙龙'}】实时运营播报：\n` +
        `• 总预约单数：${stats.totalBookings} 单（待确认 ${stats.pendingCount} / 已确认 ${stats.confirmedCount} / 已完成 ${stats.completedCount}）\n` +
        `• 在架服务项目：${stats.serviceCount} 项\n` +
        `• 累计有效营收预估：¥${stats.totalRevenue.toFixed(2)}\n` +
        `（提示：配置环境变量 LLM_API_KEY 后将自动切换至 Elpis 内置 LangGraph 大模型多轮推理模式）`,
      steps: [
        { type: 'plan', detail: '调用 booking-query Skill 获取全局排期指标' },
        { type: 'skill', name: 'booking-query', summary: { totalBookings: stats.totalBookings, totalRevenue: stats.totalRevenue } },
        { type: 'final', detail: '生成运营摘要响应' },
      ],
    };
  }
}

