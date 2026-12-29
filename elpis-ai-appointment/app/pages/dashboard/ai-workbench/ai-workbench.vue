<template>
  <div class="workbench-wrap">
    <!-- 顶部实时 KPI 指标区 -->
    <div class="kpi-grid">
      <el-card shadow="never" class="kpi-card">
        <div class="kpi-label">总预约工单数</div>
        <div class="kpi-value primary">{{ stats.totalBookings }}</div>
        <div class="kpi-sub">当前项目标识: {{ currentProjKey }}</div>
      </el-card>
      <el-card shadow="never" class="kpi-card">
        <div class="kpi-label">待确认预约</div>
        <div class="kpi-value warning">{{ stats.pendingCount }}</div>
        <div class="kpi-sub">需前台/导诊及时跟进</div>
      </el-card>
      <el-card shadow="never" class="kpi-card">
        <div class="kpi-label">已确认 / 已完成</div>
        <div class="kpi-value success">
          {{ stats.confirmedCount }} / {{ stats.completedCount }}
        </div>
        <div class="kpi-sub">在架服务目录: {{ stats.serviceCount }} 项</div>
      </el-card>
      <el-card shadow="never" class="kpi-card">
        <div class="kpi-label">累计预估营收</div>
        <div class="kpi-value">¥{{ Number(stats.totalRevenue || 0).toFixed(2) }}</div>
        <div class="kpi-sub">不含已取消预约单</div>
      </el-card>
    </div>

    <div class="main-columns">
      <!-- 左侧：AI 预约排期管家对话区 -->
      <el-card shadow="never" class="chat-panel">
        <template #header>
          <div class="panel-header">
            <div>
              <strong>{{ agentMeta.sceneTitle || 'Elpis AI 预约排期管家' }}</strong>
              <span class="sub-tip">
                （关联 Agent: <code>{{ agentMeta.agentName || 'appointment-assistant' }}</code>）
              </span>
            </div>
            <el-button size="small" @click="loadStats">刷新看板数据</el-button>
          </div>
        </template>

        <div class="quick-prompts">
          <span class="prompt-label">快捷指令：</span>
          <el-tag
            v-for="(p, idx) in quickPromptList"
            :key="idx"
            class="prompt-chip"
            effect="plain"
            @click="usePrompt(p)"
          >
            {{ p }}
          </el-tag>
        </div>

        <div class="message-list">
          <div
            v-for="(msg, index) in messages"
            :key="index"
            class="msg-row"
            :class="msg.role"
          >
            <div class="msg-bubble">
              <div class="msg-role">
                {{ msg.role === 'user' ? '管理员指令' : 'Elpis AI 预约管家' }}
                <el-tag v-if="msg.mode" size="small" type="info" style="margin-left: 8px">
                  {{ msg.mode }}
                </el-tag>
              </div>
              <pre class="msg-text">{{ msg.content }}</pre>
              <div v-if="msg.steps && msg.steps.length" class="trace-steps">
                <span v-for="(s, sIdx) in msg.steps" :key="sIdx" class="step-pill">
                  {{ s.type }}{{ s.name ? `: ${s.name}` : '' }}
                </span>
              </div>
            </div>
          </div>
        </div>

        <div class="input-bar">
          <el-input
            v-model="userInput"
            placeholder="输入自然语言，例如：查询所有待确认预约，或：帮周琳预约明天 10:00 的专家门诊 13812340000"
            @keyup.enter="sendChat"
            clearable
          />
          <el-button type="primary" :loading="sending" @click="sendChat">
            发送执行
          </el-button>
        </div>
      </el-card>

      <!-- 右侧：最近预约动态速览 -->
      <el-card shadow="never" class="recent-panel">
        <template #header>
          <strong>最近预约动态（Top 5）</strong>
        </template>
        <el-timeline v-if="stats.recentBookings && stats.recentBookings.length">
          <el-timeline-item
            v-for="item in stats.recentBookings"
            :key="item.booking_id"
            :timestamp="item.appointment_time"
            :type="item.status === '已确认' ? 'success' : item.status === '待确认' ? 'warning' : 'primary'"
          >
            <div class="timeline-title">
              <strong>{{ item.customer_name }}</strong> · {{ item.service_name }}
            </div>
            <div class="timeline-meta">
              单号 {{ item.booking_id }} | 状态：{{ item.status }} | ¥{{ item.fee }}
            </div>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无预约记录" />
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue';
import { useRoute } from 'vue-router';
import $curl from '$elpisCurl';
import { useMenuStore } from '$elpisStore/menu.js';

const route = useRoute();
const menuStore = useMenuStore();

const currentProjKey = computed(() => route.query.proj_key || window.projKey || 'clinic');

const agentMeta = computed(() => {
  const key = route.query.sider_key || route.query.key;
  const menuItem = menuStore.findMenuItem({ key: 'key', value: key });
  return menuItem?.agentConfig || {};
});

const quickPromptList = computed(() => {
  if (agentMeta.value.quickPrompts?.length) {
    return agentMeta.value.quickPrompts;
  }
  return [
    '查询当前所有待确认的预约工单',
    '播报今日预约统计与预估营收概况',
    '帮赵敏预约明天上午 10:30 的服务项目，电话 13811112222',
  ];
});

const stats = ref({
  totalBookings: 0,
  pendingCount: 0,
  confirmedCount: 0,
  completedCount: 0,
  serviceCount: 0,
  totalRevenue: 0,
  recentBookings: [],
});

const userInput = ref('');
const sending = ref(false);
const messages = ref([
  {
    role: 'assistant',
    content:
      '您好！我是同进程集成在 Elpis 服务端的智能预约管家。\n您可以直接点击上方「快捷指令」，或用自然语言让我查询排期统计、直接创建新预约工单（创建后会自动同步到 Schema 预约管理表格中）。',
  },
]);

const loadStats = async () => {
  const res = await $curl({
    method: 'get',
    url: '/api/proj/stats',
  });
  if (res && res.success) {
    stats.value = res.data;
  }
};

const usePrompt = (text) => {
  userInput.value = text;
  sendChat();
};

const sendChat = async () => {
  const text = userInput.value.trim();
  if (!text || sending.value) return;

  messages.value.push({ role: 'user', content: text });
  userInput.value = '';
  sending.value = true;

  const res = await $curl({
    method: 'post',
    url: '/api/proj/ai-chat',
    data: {
      input: text,
      threadId: `workbench-${currentProjKey.value}`,
    },
  });

  sending.value = false;

  if (res && res.success && res.data) {
    messages.value.push({
      role: 'assistant',
      mode: res.data.mode,
      content: res.data.output,
      steps: res.data.steps || [],
    });
    // 如果触发了创建预约，自动刷新右侧动态与顶部 KPI
    await loadStats();
  } else {
    messages.value.push({
      role: 'assistant',
      content: res?.message || '请求执行失败，请稍后重试。',
    });
  }
};

watch(
  () => route.query.proj_key,
  () => {
    loadStats();
  },
);

onMounted(() => {
  loadStats();
});
</script>

<style scoped>
.workbench-wrap {
  padding: 20px;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
  margin-bottom: 20px;
}
.kpi-card {
  border-radius: 10px;
}
.kpi-label {
  font-size: 13px;
  color: #64748b;
  margin-bottom: 8px;
}
.kpi-value {
  font-size: 28px;
  font-weight: 700;
  color: #0f172a;
  margin-bottom: 6px;
}
.kpi-value.primary {
  color: #2563eb;
}
.kpi-value.warning {
  color: #d97706;
}
.kpi-value.success {
  color: #16a34a;
}
.kpi-sub {
  font-size: 12px;
  color: #94a3b8;
}
.main-columns {
  display: grid;
  grid-template-columns: 1.6fr 1fr;
  gap: 18px;
}
.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.sub-tip {
  font-size: 12px;
  color: #64748b;
  margin-left: 8px;
}
.quick-prompts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 14px;
}
.prompt-label {
  font-size: 12px;
  color: #64748b;
}
.prompt-chip {
  cursor: pointer;
}
.prompt-chip:hover {
  border-color: #3b82f6;
  color: #2563eb;
}
.message-list {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 14px;
  height: 320px;
  overflow-y: auto;
  margin-bottom: 14px;
}
.msg-row {
  display: flex;
  margin-bottom: 12px;
}
.msg-row.user {
  justify-content: flex-end;
}
.msg-bubble {
  max-width: 85%;
  padding: 10px 14px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
}
.msg-row.user .msg-bubble {
  background: #eff6ff;
  border-color: #bfdbfe;
}
.msg-role {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  margin-bottom: 4px;
}
.msg-text {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.6;
  color: #1e293b;
}
.trace-steps {
  margin-top: 8px;
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.step-pill {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #334155;
}
.input-bar {
  display: flex;
  gap: 10px;
}
.timeline-title {
  font-size: 14px;
  color: #1e293b;
  margin-bottom: 3px;
}
.timeline-meta {
  font-size: 12px;
  color: #64748b;
}
</style>

