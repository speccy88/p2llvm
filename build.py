import argparse
import os
import shutil
import subprocess
import sys
import tempfile

DEBUG_BUILD_DIR = "llvm-project/build_debug"
RELEASE_BUILD_DIR = "llvm-project/build_release"
LIBP2_DIR = "libp2"
LIBP2PP_DIR = "libp2++"
LIBC_DIR = "libc"

build_dir = ""

def copy(src, dst, cwd=None, recurse=False):
    cmd = ['cp']
    if (recurse):
        cmd += ['-r']

    cmd += [src, dst]

    p = subprocess.Popen(cmd, cwd=cwd)
    p.wait()
    if p.returncode != 0:
        return False

    return True

def install_regular_file(src, dst):
    """Atomically install one non-empty regular file with a stable mode."""

    if not os.path.isfile(src) or os.path.getsize(src) == 0:
        print("ERROR: required build artifact is missing or empty: " + src,
              file=sys.stderr)
        return False

    destination = os.path.abspath(dst)
    destination_dir = os.path.dirname(destination)
    os.makedirs(destination_dir, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix="." + os.path.basename(destination) + ".",
        dir=destination_dir)

    try:
        with open(src, 'rb') as source, os.fdopen(descriptor, 'wb') as output:
            shutil.copyfileobj(source, output)
        os.chmod(temporary, 0o644)
        os.replace(temporary, destination)
    except OSError as error:
        print("ERROR: could not install {}: {}".format(destination, error),
              file=sys.stderr)
        try:
            os.close(descriptor)
        except OSError:
            pass
        try:
            os.unlink(temporary)
        except OSError:
            pass
        return False

    return True

def build_llvm(configure=True, debug=False, install_dest=None):
    '''
    if install_dest is None, then don't run install
    '''

    # create the build directory
    os.makedirs(build_dir, exist_ok=True)

    # setup cmake command
    cmake_cmd = [   'cmake', 
                    '-G', 
                    'Unix Makefiles',
		            '-DCMAKE_OSX_ARCHITECTURES=arm64',
                    '-DLLVM_INSTALL_UTILS=true',
                    '-DCMAKE_CXX_COMPILER=/opt/homebrew/opt/llvm/bin/clang++',
                    '-DLLVM_ENABLE_PROJECTS=lld;clang',
                    '-DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD=P2',
                    '-DLLVM_TARGETS_TO_BUILD=',
                    '-DCMAKE_BUILD_TYPE=Release',
                    '-DLLVM_ENABLE_BINDINGS=OFF',
                    ]

    # cmake_cmd.append("-DLLVM_ENABLE_ASSERTIONS=ON")

    if install_dest:
        cmake_cmd.append("-DCMAKE_INSTALL_PREFIX=" + install_dest)

    cmake_cmd.append("../llvm")

    # run cmake
    if (configure):
        p = subprocess.Popen(cmake_cmd, cwd=build_dir)
        p.wait()

        if p.returncode != 0:
            return False

    # build LLVM, optionally installing it
    if (install_dest):
        p = subprocess.Popen(['make', 'install', '-j32'], cwd=build_dir)
    else:
        p = subprocess.Popen(['make', '-j32'], cwd=build_dir)

    p.wait()

    if p.returncode != 0:
        return False

    # install the linker script to either the install destination or the build directory
    if (install_dest):
        if not copy('../../libp2/p2.ld', install_dest, cwd=build_dir):
            return False
        if not copy('../../libp2/p2_debug.ld', install_dest, cwd=build_dir):
            return False
    else:
        if not copy('../../libp2/p2.ld', '.', cwd=build_dir):
            return False
        if not copy('../../libp2/p2_debug.ld', '.', cwd=build_dir):
            return False

    return True

def build_libp2(install_dest, llvm, clean=False, configure=True):
    build_dir = os.path.join(LIBP2_DIR, 'build')
    os.makedirs(build_dir, exist_ok=True)

    # build libp2

    if configure:
        cmake_cmd = ['cmake', '-Dllvm=' + str(os.path.join(install_dest, 'bin')), '../']

        p = subprocess.Popen(cmake_cmd, cwd=build_dir)
        p.wait()

        if p.returncode != 0:
            return False
        

    if clean:
        p = subprocess.Popen(['make', 'clean'], cwd=build_dir)
        p.wait()
        if p.returncode != 0:
            return False

    p = subprocess.Popen(['make', 'LLVM=' + llvm, '-j8'], cwd=build_dir)
    p.wait()
    if p.returncode != 0:
        return False

    # install libp2
    install_dir = os.path.join(install_dest, "libp2")
    os.makedirs(os.path.join(install_dir, 'lib'), exist_ok=True)

    if not copy(os.path.join(build_dir, 'lib', 'libp2.a'), os.path.join(install_dir, 'lib', 'libp2.a')):
        return False

    # NuttX links with ld.lld directly, so keep the compiler ABI runtime in a
    # standalone archive as well as embedding it in libp2.a.  Consumers which
    # already supply their own C runtime can then use the soft-float/integer
    # helpers without accidentally importing libp2 startup or libc shims.
    if not install_regular_file(
            os.path.join(build_dir, 'lib', 'builtins',
                         'libcompiler_builtins.a'),
            os.path.join(install_dir, 'lib', 'libcompiler_builtins.a')):
        return False

    if not copy(os.path.join(build_dir, 'lib', 'p2db', 'libp2db.a'), os.path.join(install_dir, 'lib', 'libp2db.a')):
        return False

    if not copy(os.path.join(LIBP2_DIR, 'include'), install_dir, recurse=True):
        return False

    return True

def build_libp2pp(install_dest, llvm, clean=False, configure=True):
    build_dir = os.path.join(LIBP2PP_DIR, 'build')
    os.makedirs(build_dir, exist_ok=True)

    # build libp2++
    if configure:
        cmake_cmd = ['cmake', '-Dllvm=' + str(os.path.join(install_dest, 'bin')), '../']

        p = subprocess.Popen(cmake_cmd, cwd=build_dir)
        p.wait()

        if p.returncode != 0:
            return False
        

    if clean:
        p = subprocess.Popen(['make', 'clean'], cwd=build_dir)
        p.wait()
        if p.returncode != 0:
            return False

    p = subprocess.Popen(['make', 'LLVM=' + llvm, '-j8'], cwd=build_dir)
    p.wait()
    if p.returncode != 0:
        return False

    # install libp2
    install_dir = os.path.join(install_dest, "libp2")
    os.makedirs(os.path.join(install_dir, 'lib'), exist_ok=True)

    # if not copy(os.path.join(build_dir, 'lib', 'libp2++.a'), os.path.join(install_dir, 'lib', 'libp2++.a')):
    #     return False

    if not copy(os.path.join(LIBP2PP_DIR, 'include'), install_dir, recurse=True):
        return False

    return True

def build_libc(install_dest, llvm, clean=False, configure=True):
    build_dir = os.path.join(LIBC_DIR, 'build')
    os.makedirs(build_dir, exist_ok=True)

    # build libc
    if configure:
        cmake_cmd = ['cmake', '-Dllvm=' + str(os.path.join(install_dest, 'bin')), '../']

        p = subprocess.Popen(cmake_cmd, cwd=build_dir)
        p.wait()

        if p.returncode != 0:
            return False
        

    if clean:
        p = subprocess.Popen(['make', 'clean'], cwd=build_dir)
        p.wait()
        if p.returncode != 0:
            return False

    p = subprocess.Popen(['make', 'LLVM=' + llvm, '-j8'], cwd=build_dir)
    p.wait()
    if p.returncode != 0:
        return False

    # install libc
    install_dir = os.path.join(install_dest, "libc")
    os.makedirs(os.path.join(install_dir, 'lib'), exist_ok=True)

    if not copy(os.path.join(build_dir, 'libc.a'), os.path.join(install_dir, 'lib', 'libc.a')):
        return False

    if not copy(os.path.join(LIBC_DIR, 'include'), install_dir, recurse=True):
        return False

    return True

def main():
    global build_dir

    parser = argparse.ArgumentParser(description='P2 LLVM Build Script')
    parser.add_argument('--configure', nargs='?', const=True, default=False)
    parser.add_argument('--skip_llvm', nargs='?', const=True, default=False)
    parser.add_argument('--skip_libc', nargs='?', const=True, default=False)
    parser.add_argument('--skip_libp2', nargs='?', const=True, default=False)
    parser.add_argument('--clean', nargs='?', const=True, default=False)
    parser.add_argument('--debug', nargs='?', const=True, default=False)
    parser.add_argument('--install', type=str, required=False)
    
    args = parser.parse_args()

    configure = args.configure
    skip_llvm = args.skip_llvm
    skip_libc = args.skip_libc
    skip_libp2 = args.skip_libp2
    install_dest = args.install
    debug = args.debug
    clean = args.clean

    # set up build directory
    if (debug):
        build_dir = DEBUG_BUILD_DIR
    else:
        build_dir = RELEASE_BUILD_DIR

    if install_dest:
        llvm = os.path.abspath(install_dest)
    else:
        llvm = os.path.abspath(build_dir)

    # build LLVM
    if not skip_llvm:
        if not build_llvm(configure, debug, install_dest):
            return 1

    # build libp2
    if not skip_libp2:
        if (install_dest):
            if not build_libp2(install_dest, llvm, clean, configure):
                return 1
            if not build_libp2pp(install_dest, llvm, clean, configure):
                return 1
        else:
            if not build_libp2(build_dir, llvm, clean, configure):
                return 1
            if not build_libp2pp(build_dir, llvm, clean, configure):
                return 1

    # build libc
    if not skip_libc:
        if (install_dest):
            r = build_libc(install_dest, llvm, clean, configure)
        else:
            r = build_libc(build_dir, llvm, clean, configure)

        if not r:
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
