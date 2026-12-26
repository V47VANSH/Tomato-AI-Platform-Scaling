# One recipe for every Go program here:  docker build --build-arg PROGRAM=mockprovider gateway

# Stage 1 has the Go compiler, about 1 GB. Nothing of it stays, except the program that we copy out in stage 2.
FROM golang:1.27.5-bookworm AS build
ARG PROGRAM
WORKDIR /source
COPY . .
# CGO_ENABLED=0 makes one file that needs no system library, so it also runs on Alpine.
# The two cache folders make the next build fast. They are not part of the image.
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 go build -trimpath -o /program ./cmd/${PROGRAM}

# Stage 2 is what runs. Alpine is small, and has the certificates for HTTPS and "wget" for the health check.
FROM alpine:3.22
# The base image is rebuilt only now and then, and its packages get their repairs earlier.
RUN apk --no-cache upgrade
COPY --from=build /program /usr/local/bin/program
# The only folder a program may write to. A volume that is mounted here gets the same owner.
RUN install -d -o 10001 -g 10001 -m 700 /state
# Not root. If somebody breaks into the program, they are a user without rights.
USER 10001:10001
CMD ["program"]
