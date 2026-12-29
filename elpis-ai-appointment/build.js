const { frontendBuild } = require('@fsiaonma/elpis');

// _ENV='local' 启动 Vite 开发服务器(9002 HMR)；_ENV='production' 执行生产打包至 app/public/dist
frontendBuild(process.env._ENV || 'production');

