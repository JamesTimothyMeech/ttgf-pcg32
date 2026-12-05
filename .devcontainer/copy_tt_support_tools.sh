#! /bin/sh

if [ ! -e tt ]; then   # copy once; later starts keep the existing checkout
    cp -R /ttsetup/tt-support-tools tt
    cd tt && git pull && cd ..
fi
