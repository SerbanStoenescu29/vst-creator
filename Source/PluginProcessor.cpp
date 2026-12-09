#include "PluginProcessor.h"
#include "PluginEditor.h"

SimpleDelayAudioProcessor::SimpleDelayAudioProcessor()
    : AudioProcessor(BusesProperties()
          .withInput("Input", juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
}

juce::AudioProcessorValueTreeState::ParameterLayout SimpleDelayAudioProcessor::createParameterLayout()
{
    juce::AudioProcessorValueTreeState::ParameterLayout layout;

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayTime",
        "Delay Time",
        juce::NormalisableRange<float>(1.0f, 2000.0f, 1.0f),
        500.0f,
        juce::String(),
        juce::AudioProcessorParameter::inputGain
    ));

    return layout;
}

void SimpleDelayAudioProcessor::prepareToPlay(double sr, int samplesPerBlock)
{
    sampleRate = sr;
    juce::ignoreUnused(samplesPerBlock);

    // Allocate buffer for 2000 ms of audio at the sample rate
    delayBufferLength = static_cast<int>(sampleRate * 2.0);
    delayBuffer.calloc(delayBufferLength);
    writePos = 0;
}

void SimpleDelayAudioProcessor::releaseResources()
{
    delayBuffer.free();
}

bool SimpleDelayAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto input = layouts.getMainInputChannelSet();
    const auto output = layouts.getMainOutputChannelSet();
    return input == output &&
           (output == juce::AudioChannelSet::mono() ||
            output == juce::AudioChannelSet::stereo());
}

void SimpleDelayAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer,
                                              juce::MidiBuffer& midiMessages)
{
    juce::ScopedNoDenormals noDenormals;
    juce::ignoreUnused(midiMessages);

    if (delayBuffer == nullptr || delayBufferLength == 0)
        return;

    auto delayTimeMs = apvts.getRawParameterValue("delayTime")->load();
    auto delaySamples = static_cast<int>(delayTimeMs * sampleRate / 1000.0f);

    int numChannels = buffer.getNumChannels();
    int numSamples = buffer.getNumSamples();

    for (int ch = 0; ch < numChannels; ++ch)
    {
        auto* writePtr = buffer.getWritePointer(ch);

        for (int s = 0; s < numSamples; ++s)
        {
            // Calculate read position (wrap around)
            int readPos = writePos - delaySamples;
            if (readPos < 0)
                readPos += delayBufferLength;

            // Read from delay buffer and write to output
            float delayedSample = delayBuffer[readPos];
            
            // Write input to delay buffer
            float inputSample = writePtr[s];
            delayBuffer[writePos] = inputSample;

            // Output the delayed sample
            writePtr[s] = delayedSample;

            // Increment write position with wrap-around
            writePos++;
            if (writePos >= delayBufferLength)
                writePos = 0;
        }
    }
}

juce::AudioProcessorEditor* SimpleDelayAudioProcessor::createEditor()
{
    return new SimpleDelayAudioProcessorEditor(*this);
}

void SimpleDelayAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyState();
    std::unique_ptr<juce::XmlElement> xml(state.createXml());
    copyXmlToBinary(*xml, destData);
}

void SimpleDelayAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xmlState(getXmlFromBinary(data, sizeInBytes));
    if (xmlState.get() != nullptr)
        if (xmlState->hasTagName(apvts.state.getType()))
            apvts.replaceState(juce::ValueTree::fromXml(*xmlState));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new SimpleDelayAudioProcessor();
}
