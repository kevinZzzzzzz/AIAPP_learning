import React from 'react';
import { Link } from 'react-router-dom';
import styles from './index.module.scss';

const NotFound: React.FC = () => {
  return (
    <div className={styles.wrap}>
      <h1>404</h1>
      <p>抱歉，您访问的研发流水线页面不存在</p>
      <Link to="/home" className={styles.backLink}>
        返回 CodeHelm 控制台
      </Link>
    </div>
  );
};

export default NotFound;
