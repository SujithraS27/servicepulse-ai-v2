import importlib.util, traceback, sys
spec = importlib.util.spec_from_file_location('test_opt_out', r'D:\servicepulse-ai-v2-pilot-control-room\v2\tests\test_opt_out_segregation.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
try:
    mod.test_opt_out_segregation()
    print('opt-out segregation test passed')
except Exception as e:
    print('opt-out segregation test FAILED')
    traceback.print_exc()
    sys.exit(1)
