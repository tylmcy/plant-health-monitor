"""回环监听确保外部请求只能经过受控反向代理。"""
bind = "127.0.0.1:8001"
workers = 2
threads = 1
timeout = 60
accesslog = "-"
errorlog = "-"
capture_output = True
forwarded_allow_ips = "127.0.0.1,::1"
