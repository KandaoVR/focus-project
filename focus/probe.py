import time
from .studio import Studio
from .vision import features, displacement


def main():
    with Studio() as s, s.take():
        time.sleep(.5)
        image = s.frame()
        print('Frame', image.shape)
        home = features(image)
        for angle in [5, -5]:
            start = time.monotonic()
            state = s.pan(angle, 20)
            print('Pan', angle, state['status'], 'settled', state.get('settled'),
                  'ack ms', round(1000 * (time.monotonic() - start)))
            while time.monotonic() - start < 1.7:
                delta = displacement(home, features(s.frame()))
                print(round(time.monotonic() - start, 3), None if delta is None else delta.round(1))
                time.sleep(.055)


if __name__ == "__main__":
    main()
