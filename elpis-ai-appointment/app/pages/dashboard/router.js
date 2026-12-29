/**
 * Elpis 前端扩展点 2：扩展 Dashboard 自定义业务路由
 * 同时注册顶部菜单 custom 视图与侧边栏 sider 内嵌 custom 视图
 */
export default ({ routes, siderRoutes }) => {
  routes.push({
    path: '/view/dashboard/ai-workbench',
    component: () => import('./ai-workbench/ai-workbench.vue'),
  });

  siderRoutes.push({
    path: 'ai-workbench',
    component: () => import('./ai-workbench/ai-workbench.vue'),
  });
};

